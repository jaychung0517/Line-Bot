"""即時繪圖題庫：讀取 V2 案例包（無 PNG），在伺服器端按需繪製盲看／複盤圖。

案例包來源（擇一）：
  - 本機檔案路徑（開發測試）
  - Supabase 私有 Storage 物件（正式部署，沿用既有私有 bucket 與後端金鑰）
圖片只在伺服器端繪製；複盤圖在使用者按「揭露」之前只存在伺服器快取，不送到瀏覽器。
"""
import hashlib
import io
import json
import zipfile
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import kline_render

FORMAT = "KLINE_LIVE_PACK_V1"
MAX_PACK_BYTES = 400_000_000
MAX_CACHE = 24
SERIES = ("x", "open", "high", "low", "close", "ema5", "ema10", "ema20", "ema23", "ema60",
          "vol_m", "vma5", "vma20")


def parse_pack(blob: bytes):
    """回傳 (rows, windows)。驗證 manifest 與兩個成員的 SHA256。"""
    if len(blob) > MAX_PACK_BYTES:
        raise ValueError("案例包超過大小上限")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        manifest = json.loads(z.read("manifest.json"))
        cases_b, win_b = z.read("cases.json"), z.read("windows.parquet")
    if manifest.get("format") != FORMAT:
        raise ValueError("案例包格式不支援")
    if hashlib.sha256(cases_b).hexdigest() != manifest["cases_sha256"] or \
            hashlib.sha256(win_b).hexdigest() != manifest["windows_sha256"]:
        raise ValueError("案例包 SHA256 不符")
    data = json.loads(cases_b)
    rows = data["cases"]
    if len(rows) != manifest["case_count"] or len({r["chart_id"] for r in rows}) != len(rows):
        raise ValueError("案例數或 chart_id 不一致")
    # 固定的題庫系列識別碼，重建／擴充案例包時收藏與輪次不會失效
    dataset_sha = manifest.get("series_sha256") or manifest["cases_sha256"]
    for r in rows:
        r["dataset_sha"] = dataset_sha
    # 直接用 pyarrow 讀欄位（不經 pandas），降低常駐記憶體；案例包內每題的列是連續且依 x 排序
    table = pq.read_table(io.BytesIO(win_b), columns=["chart_id", *SERIES])
    ids = np.asarray(table.column("chart_id").to_pylist(), dtype=object)
    cols = {k: table.column(k).to_numpy().astype("int16" if k == "x" else "float32", copy=False)
            for k in SERIES}
    del table
    cut = np.flatnonzero(ids[1:] != ids[:-1]) + 1
    starts = np.r_[0, cut]
    ends = np.r_[cut, len(ids)]
    windows = {}
    for s0, e0 in zip(starts, ends):
        cid = ids[s0]
        if cid in windows or np.any(np.diff(cols["x"][s0:e0]) != 1):
            raise ValueError("案例包 K 線資料順序錯誤")
        windows[cid] = {k: v[s0:e0] for k, v in cols.items()}
    del ids
    pa.default_memory_pool().release_unused()
    missing = [r["chart_id"] for r in rows if r["chart_id"] not in windows]
    if missing:
        raise ValueError(f"{len(missing)} 題缺少 K 線資料")
    return rows, windows


def merge_packs(blobs):
    """合併多個案例包（例如依年份拆檔）。同一題出現在多個包時只保留一次；
    所有包必須屬於同一題庫系列（dataset_sha 相同），否則收藏與輪次的鍵會混亂。"""
    rows, windows, series = [], {}, set()
    for blob in blobs:  # 可為產生器：一次只持有一個案例包的原始位元組
        r, w = parse_pack(blob)
        del blob
        for row in r:
            series.add(row["dataset_sha"])
            if row["chart_id"] not in windows:
                rows.append(row)
                windows[row["chart_id"]] = w[row["chart_id"]]
    if not rows:
        raise ValueError("沒有可用的案例包")
    if len(series) != 1:
        raise ValueError("案例包屬於不同題庫系列，不能合併")
    rows.sort(key=lambda r: (r["T"], r["chart_id"]))
    return rows, windows


class LiveRenderer:
    """伺服器端繪圖＋小型快取＋單執行緒預先繪製。"""

    def __init__(self, windows):
        self._w = windows
        self._cache = OrderedDict()
        self._futures = {}
        self._lock = Lock()
        self._render_lock = Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="kline-live-render")

    def _render(self, row, view):
        w = self._w[row["chart_id"]]
        with self._render_lock:
            if view == "blind":
                return kline_render.render_blind(w, row)
            return kline_render.render_reveal(w, row)

    def _key(self, row, view):
        return (row["dataset_sha"], row["chart_id"], view)

    def _remember(self, k, data):
        with self._lock:
            self._cache[k] = data
            self._cache.move_to_end(k)
            while len(self._cache) > MAX_CACHE:
                self._cache.popitem(last=False)
            self._futures.pop(k, None)

    def get(self, row, view):
        """回傳 (png_bytes, cache_hit)。"""
        k = self._key(row, view)
        with self._lock:
            if k in self._cache:
                self._cache.move_to_end(k)
                return self._cache[k], True
            fut = self._futures.get(k)
        if fut is not None:
            try:
                data = fut.result(timeout=20)
                self._remember(k, data)
                return data, True
            except Exception:
                pass
        data = self._render(row, view)
        self._remember(k, data)
        return data, False

    def prefetch(self, row, view):
        k = self._key(row, view)
        with self._lock:
            if k in self._cache or k in self._futures:
                return
            fut = self._pool.submit(self._render, row, view)
            self._futures[k] = fut

        def done(f, k=k):
            try:
                self._remember(k, f.result())
            except Exception:
                with self._lock:
                    self._futures.pop(k, None)
        fut.add_done_callback(done)

    def clear(self):
        with self._lock:
            self._cache.clear()
            self._futures.clear()
