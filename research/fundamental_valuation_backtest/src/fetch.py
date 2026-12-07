"""FinMind 與官方來源抓取層：快取、速率限制、重試退避、manifest（SHA-256）。

原則
- 同一資料集、同一代號、同一日期區間只抓一次：結果存在 data/raw/finmind/<資料集>/<代號>_<起>_<迄>.parquet，
  已存在就跳過；「免費方案不提供」或「查無資料」也記錄在 manifest，不重抓。
- 速率限制：滾動 3600 秒內的請求數不超過上限（有 token 570、匿名 270）。請求時間記錄在 data/state/request_log.json，
  中斷續跑時仍有效。FinMind 回 402／429 立即停止本輪，下一輪再續。
- token 只從環境變數讀取（config fetch.token_env），只放在 HTTP header，不寫入任何檔案或 log。
- 原始回應 bytes 計算 SHA-256，連同 parquet 檔的 SHA-256、筆數、抓取時間寫入 data/manifest.csv。

用法
  python -m research.fundamental_valuation_backtest.src.fetch --mode pilot   # 10 檔驗證欄位
  python -m research.fundamental_valuation_backtest.src.fetch --mode full    # 全市場（可中斷續跑）
  python -m research.fundamental_valuation_backtest.src.fetch --mode phase2  # 外資買賣超
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.finmindtrade.com/api/v4/data"
UA = {"User-Agent": "Mozilla/5.0 (research; fundamental valuation backtest)"}

OFFICIAL = {
    # 名稱: (網址樣板, 最早可查年份)
    "twse_exright": ("https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate={y}0101&endDate={y}1231&response=json", 2005),
    "tpex_exright": ("https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate={y}/01/01&endDate={y}/12/31&response=json", 2007),
    "twse_reduction": ("https://www.twse.com.tw/rwd/zh/reducation/TWTAUU?startDate={y}0101&endDate={y}1231&response=json", 2011),
    "tpex_reduction": ("https://www.tpex.org.tw/www/zh-tw/bulletin/revivt?startDate={y}/01/01&endDate={y}/12/31&response=json", 2007),
}
OFFICIAL_ONCE = {
    "twse_company_basic.json": "https://openapi.twse.com.tw/v1/opendata/t187ap03_L",
    "tpex_company_basic.csv": "https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv",
}
MANIFEST_COLS = ["file", "source", "dataset", "data_id", "start", "end", "status", "rows",
                 "sha256_response", "sha256_file", "fetched_at_utc", "note"]


class QuotaStop(Exception):
    """FinMind 回報額度用盡（402／429）：本輪停止。"""


class TimeBudgetStop(Exception):
    """本輪時間用完。"""


def load_config(path: Path | None = None) -> dict:
    return yaml.safe_load((path or ROOT / "config.yaml").read_text(encoding="utf-8"))


def data_dir() -> Path:
    return Path(os.environ.get("FVB_DATA_DIR", ROOT / "data"))


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_token(cfg: dict) -> str:
    for name in cfg["fetch"]["token_env"]:
        v = os.environ.get(name, "").strip()
        if v:
            return v
    return ""


# ------------------------------------------------------------------ manifest
class Manifest:
    def __init__(self, path: Path):
        self.path = path
        self.rows: dict[str, dict] = {}
        if path.is_file():
            with path.open(encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    self.rows[r["file"]] = r

    def has(self, file: str) -> bool:
        return file in self.rows

    def add(self, **r):
        self.rows[r["file"]] = {k: r.get(k, "") for k in MANIFEST_COLS}
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=MANIFEST_COLS)
            w.writeheader()
            for k in sorted(self.rows):
                w.writerow(self.rows[k])
        tmp.replace(self.path)


# ------------------------------------------------------------------ 速率限制
class RateLimiter:
    """滾動 3600 秒視窗。請求時間持久化，跨程序仍有效。"""

    def __init__(self, path: Path, cap: int, deadline: float, clock=time.time, sleep=time.sleep):
        self.path, self.cap, self.deadline = path, cap, deadline
        self.clock, self.sleep = clock, sleep
        self.stamps: list[float] = []
        if path.is_file():
            self.stamps = json.loads(path.read_text())

    def _prune(self):
        t = self.clock()
        self.stamps = [s for s in self.stamps if t - s < 3600]

    def acquire(self):
        self._prune()
        if len(self.stamps) >= self.cap:
            wait = self.stamps[0] + 3600 - self.clock() + 1
            if self.clock() + wait > self.deadline:
                raise TimeBudgetStop(f"額度已滿，需等 {wait:.0f} 秒，超過本輪時間")
            self.sleep(wait)
            self._prune()
        self.stamps.append(self.clock())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.stamps))

    def used_last_hour(self) -> int:
        self._prune()
        return len(self.stamps)


# ------------------------------------------------------------------ FinMind
@dataclass
class Result:
    status: str          # ok / empty / not_available / error
    body: bytes
    df: pd.DataFrame | None
    note: str = ""


def classify(code: int, body: bytes) -> Result:
    """把 HTTP 狀態與回應內容轉成結果；額度用盡丟 QuotaStop。"""
    if code in (402, 429):
        raise QuotaStop(f"HTTP {code}")
    try:
        j = json.loads(body)
    except ValueError:
        return Result("error", body, None, f"HTTP {code} 非 JSON")
    msg = str(j.get("msg", ""))
    st = j.get("status", code)
    if st in (402, 429) or "upper limit" in msg.lower():
        raise QuotaStop(msg[:80])
    if code == 400 and "level" in msg.lower():
        return Result("not_available", body, None, "免費方案不提供")
    if code != 200 or st != 200:
        return Result("error", body, None, f"HTTP {code} status {st} {msg[:60]}")
    data = j.get("data") or []
    df = pd.DataFrame(data)
    return Result("ok" if len(df) else "empty", body, df)


class FinMind:
    def __init__(self, cfg: dict, limiter: RateLimiter, session=None):
        self.cfg, self.limiter = cfg, limiter
        self.token = get_token(cfg)
        self.s = session or requests.Session()
        self.calls = 0

    def get(self, dataset: str, data_id: str | None = None, start: str | None = None, end: str | None = None) -> Result:
        params = {"dataset": dataset}
        if data_id:
            params["data_id"] = data_id
        if start:
            params["start_date"] = start
        if end:
            params["end_date"] = end
        headers = dict(UA)
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        tries, back = self.cfg["fetch"]["retry"]["tries"], self.cfg["fetch"]["retry"]["backoff_seconds"]
        last = None
        for i in range(tries):
            self.limiter.acquire()
            self.calls += 1
            try:
                r = self.s.get(API, params=params, headers=headers, timeout=120)
            except requests.RequestException as e:
                last = Result("error", b"", None, type(e).__name__)
                time.sleep(back * (i + 1))
                continue
            res = classify(r.status_code, r.content)
            if res.status == "error" and (r.status_code >= 500 or "非 JSON" in res.note):
                last = res
                time.sleep(back * (i + 1))
                continue
            return res
        return last


# ------------------------------------------------------------------ 快取
def cache_name(dataset: str, data_id: str | None, start: str | None, end: str | None) -> str:
    return f"raw/finmind/{dataset}/{data_id or 'ALL'}_{start or 'NA'}_{end or 'NA'}.parquet"


def write_parquet(df: pd.DataFrame, path: Path) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, compression="zstd")
    b = buf.getvalue()
    path.write_bytes(b)
    return b


def fetch_finmind(fm: FinMind, man: Manifest, base: Path, dataset: str, data_id=None, start=None, end=None) -> str:
    """抓一筆（已在 manifest 就跳過）。回傳狀態。"""
    name = cache_name(dataset, data_id, start, end)
    if man.has(name):
        return "cached"
    res = fm.get(dataset, data_id, start, end)
    row = dict(file=name, source="FinMind", dataset=dataset, data_id=data_id or "", start=start or "", end=end or "",
               status=res.status, rows=0 if res.df is None else len(res.df),
               sha256_response=sha256(res.body) if res.body else "", fetched_at_utc=now_utc(), note=res.note)
    if res.status == "error":
        print(f"  ! {dataset} {data_id}: {res.note}")
        return "error"          # 不寫 manifest，下輪重試
    if res.status == "ok":
        row["sha256_file"] = sha256(write_parquet(res.df, base / name))
    man.add(**row)
    return res.status


def fetch_official(man: Manifest, base: Path, years: tuple[int, int], deadline: float) -> None:
    jobs = [(f"raw/official/{n}_{y}.json", tpl.format(y=y))
            for n, (tpl, first) in OFFICIAL.items() for y in range(max(first, years[0]), years[1] + 1)]
    jobs += [(f"raw/official/{n}", u) for n, u in OFFICIAL_ONCE.items()]
    for name, url in jobs:
        if man.has(name):
            continue
        if time.time() > deadline:
            raise TimeBudgetStop("官方來源")
        body = b""
        for i in range(4):
            try:
                r = requests.get(url, headers=UA, timeout=90)
                body = r.content
                if r.status_code == 200 and not body.lstrip().startswith(b"<"):
                    break
            except requests.RequestException:
                pass
            body = b""
            time.sleep(20 * (i + 1))
        time.sleep(6)               # 官方網站保持低頻率
        if not body:
            print(f"  ! 官方來源失敗 {name}")
            continue
        p = base / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        man.add(file=name, source=url.split("/")[2], dataset=name.split("/")[-1], status="ok",
                sha256_response=sha256(body), sha256_file=sha256(body), fetched_at_utc=now_utc())


# ------------------------------------------------------------------ 要抓哪些股票
ORDINARY = re.compile(r"^[1-9]\d{3}$")


def is_ordinary_code(code: str) -> bool:
    """4 位數字、不以 0 開頭（ETF）、不是 91xx（存託憑證 TDR）。"""
    return bool(ORDINARY.match(code)) and not code.startswith("91")


def fetch_ids(info: pd.DataFrame, delist: pd.DataFrame, cfg: dict) -> list[str]:
    """上市＋上櫃普通股（現存）＋ delisted_since 之後下市的普通股。

    - 已知屬於金融保險業者先不抓（主測試排除，省額度）；下市股多半沒有產業別，一律抓，之後在股票池再判斷。
    - 只出現在興櫃、從未上市櫃的股票不抓。"""
    fin = info["industry_category"].astype(str).str.contains("金融|保險|證券")
    listed = info[info["type"].isin(["twse", "tpex"])]
    fin_codes = set(info.loc[fin, "stock_id"])
    cur = {c for c in listed["stock_id"] if is_ordinary_code(c)}
    if cfg["universe"]["exclude_financials"]:
        cur -= fin_codes
    dl = delist[delist["date"] >= cfg["fetch"]["delisted_since"]]
    old = {c for c in dl["stock_id"] if is_ordinary_code(c)} - (fin_codes if cfg["universe"]["exclude_financials"] else set())
    return sorted(cur | old)


# ------------------------------------------------------------------ 主流程
def run(mode: str, cfg: dict, max_minutes: float | None = None) -> dict:
    base = data_dir()
    man = Manifest(base / "manifest.csv")
    f = cfg["fetch"]
    start, end = f["start_date"], f["end_date"]
    deadline = time.time() + 60 * (max_minutes or f["max_minutes_per_run"])
    token = get_token(cfg)
    cap = f["max_requests_per_hour_token"] if token else f["max_requests_per_hour_anon"]
    lim = RateLimiter(base / "state" / "request_log.json", cap, deadline)
    fm = FinMind(cfg, lim)
    print(f"模式 {mode}；token：{'有' if token else '無（匿名額度）'}；每小時上限 {cap}；過去一小時已用 {lim.used_last_hour()}")
    stats = {"mode": mode, "stop_reason": "done", "calls": 0}
    try:
        for ds in f["global_datasets"]:
            fetch_finmind(fm, man, base, ds)
        for b in f["benchmark_requests"]:
            fetch_finmind(fm, man, base, b["dataset"], b["data_id"], start, end)
        if mode != "pilot":
            fetch_official(man, base, tuple(f["official_years"]), deadline)
        info = pd.read_parquet(base / cache_name("TaiwanStockInfo", None, None, None))
        delist = pd.read_parquet(base / cache_name("TaiwanStockDelisting", None, None, None))
        if mode == "pilot":
            ids, dsets = f["pilot_ids"], f["per_stock_datasets"]
            for c in f["per_check_ids"]:
                fetch_finmind(fm, man, base, "TaiwanStockPER", c, start, end)
        elif mode == "phase2":
            ids, dsets = fetch_ids(info, delist, cfg), f["per_stock_datasets_phase2"]
        else:
            ids, dsets = fetch_ids(info, delist, cfg), f["per_stock_datasets"]
        stats["n_ids"] = len(ids)
        for i, c in enumerate(ids):
            if time.time() > deadline:
                raise TimeBudgetStop("時間用完")
            for ds in dsets:
                fetch_finmind(fm, man, base, ds, c, start, end)
            if i % 50 == 0:
                print(f"  {i}/{len(ids)} {c}  本輪請求 {fm.calls}")
    except QuotaStop as e:
        stats["stop_reason"] = f"quota: {e}"
    except TimeBudgetStop as e:
        stats["stop_reason"] = f"time: {e}"
    stats["calls"] = fm.calls
    stats.update(progress(man, cfg, base, mode))
    stats["finished_at_utc"] = now_utc()
    (base / "state").mkdir(parents=True, exist_ok=True)
    (base / "state" / f"fetch_status_{mode}.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1))
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    return stats


def progress(man: Manifest, cfg: dict, base: Path, mode: str) -> dict:
    f = cfg["fetch"]
    try:
        info = pd.read_parquet(base / cache_name("TaiwanStockInfo", None, None, None))
        delist = pd.read_parquet(base / cache_name("TaiwanStockDelisting", None, None, None))
    except FileNotFoundError:
        return {}
    ids = f["pilot_ids"] if mode == "pilot" else fetch_ids(info, delist, cfg)
    dsets = f["per_stock_datasets_phase2"] if mode == "phase2" else f["per_stock_datasets"]
    need = [cache_name(d, c, f["start_date"], f["end_date"]) for c in ids for d in dsets]
    done = sum(man.has(n) for n in need)
    st = pd.Series([man.rows[n]["status"] for n in need if man.has(n)]).value_counts().to_dict()
    return {"needed": len(need), "done": done, "remaining": len(need) - done, "status_counts": st,
            "complete": done == len(need)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pilot", "full", "phase2"], default="pilot")
    ap.add_argument("--max-minutes", type=float, default=None)
    a = ap.parse_args()
    run(a.mode, load_config(), a.max_minutes)


if __name__ == "__main__":
    main()
