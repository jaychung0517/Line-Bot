"""V2 資料整合：把 Drive 上 33 包已凍結的個股原始行情合併成單一 parquet，並抓取少量輔助資料。

- 個股原始包：沿用 research_market_daily 的 Drive 讀取與 SHA 驗證（sources.json 凍結清單），不重抓行情。
- 輔助資料：FinMind 全市場資料集各 1 次請求（先查共用額度），加上證交所／櫃買中心公開 OpenAPI。
- 輸出到 --out 目錄，由 workflow 上傳為 Actions artifact；不寫回 Drive、不改既有封存。
"""
import argparse
import hashlib
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from research_market_daily.audit import CONFIG, checked_zip, digest
from research_market_daily.run import Drive, archive

FINMIND = "https://api.finmindtrade.com/api/v4/data"
USAGE = "https://api.web.finmindtrade.com/v2/user_info"
QUOTA_CAP = 550  # 與既有研究流程相同的共用帳號安全上限（每滾動小時）

FINMIND_DATASETS = [
    ("TaiwanStockInfo", {}),
    ("TaiwanStockDelisting", {}),
    ("TaiwanStockPrice_TAIEX", {"dataset": "TaiwanStockPrice", "data_id": "TAIEX",
                                "start_date": "2015-01-01", "end_date": "2026-11-30"}),
    ("TaiwanStockDividendResult", {"start_date": "2015-01-01", "end_date": "2026-11-30"}),
    ("TaiwanStockDividend", {"start_date": "2015-01-01", "end_date": "2026-11-30"}),
    ("TaiwanStockCapitalReductionReferencePrice", {"start_date": "2015-01-01", "end_date": "2026-11-30"}),
    ("TaiwanStockSplitPrice", {"start_date": "2015-01-01", "end_date": "2026-11-30"}),
    ("TaiwanStockParValueChange", {"start_date": "2015-01-01", "end_date": "2026-11-30"}),
    ("TaiwanStockSuspended", {"start_date": "2015-01-01", "end_date": "2026-11-30"}),
]

OPENAPI = [
    ("twse_listed_companies", "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"),
    ("tpex_otc_companies", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"),
    ("tpex_emerging_companies", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_R"),
]

COLS = {"stock_id": "code", "date": "date", "open": "open", "max": "high", "min": "low", "close": "close",
        "Trading_Volume": "volume", "Trading_money": "money", "Trading_turnover": "turnover", "spread": "spread"}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def http(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "research-v2/1.0", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:2000]
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        return 0, str(e).encode()


def build_stock(out, log):
    cfg = json.loads(CONFIG.read_bytes())
    items = [b for b in cfg["batches"] if b["kind"] == "stock"]
    store = Drive()
    frames, inv = [], []
    for item in items:
        members = archive(store, item)  # 驗 ZIP SHA 與 payload SHA，不符即中止
        manifest = json.loads(members["batch_manifest.json"])["observed"]
        rows = 0
        for rec in manifest:
            raw = members[f"raw/{rec['code']}.json"]
            if digest(raw) != rec["raw_response_sha256"]:
                raise RuntimeError(f"member SHA mismatch {item['name']} {rec['code']}")
            data = json.loads(raw).get("data") or []
            if not data:
                continue
            df = pd.DataFrame(data)
            df = df[[c for c in COLS if c in df.columns]].rename(columns=COLS)
            df["code"] = df["code"].astype(str)
            df["period"] = item["period"]
            df["archive"] = item["name"]
            frames.append(df)
            rows += len(df)
        inv.append({"name": item["name"], "period": item["period"], "codes": len(manifest), "rows": rows})
        log(f"{item['name']}: {len(manifest)} codes, {rows} rows")
    df = pd.concat(frames, ignore_index=True)
    for c in ("open", "high", "low", "close", "spread"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    for c in ("volume", "money", "turnover"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(-1).astype("int64")
    dup = int(df.duplicated(["code", "date"]).sum())
    df = df.sort_values(["code", "date", "archive"]).reset_index(drop=True)
    path = out / "stock_daily.parquet"
    df.to_parquet(path, index=False, compression="zstd")
    cal = cfg["calendar"]
    raw = store.get(cal["name"])
    cal_info = {"name": cal["name"], "found": raw is not None}
    if raw is not None and digest(raw) == cal["sha256"]:
        members = checked_zip(raw)
        member = members.get("raw/01_trading_dates.json")
        if member is not None and digest(member) == cal["member_sha256"]:
            (out / "trading_dates_raw.json").write_bytes(member)
            cal_info["saved"] = True
    return {"archives": inv, "rows": len(df), "codes": int(df["code"].nunique()),
            "duplicate_code_date": dup, "date_min": df["date"].min(), "date_max": df["date"].max(),
            "parquet_sha256": sha(path.read_bytes()), "calendar": cal_info}


def quota(token):
    st, b = http(USAGE, {"Authorization": "Bearer " + token}, 20)
    if st != 200:
        return None
    j = json.loads(b)
    return {"used": j.get("user_count"), "limit": j.get("api_request_limit")}


def build_supplementary(out, log):
    sup = out / "supplementary"
    sup.mkdir()
    report = {}
    token = os.environ.get("FINMIND_API_TOKEN", "")
    q = quota(token) if token else None
    report["finmind_quota_before"] = q
    ok = bool(q and isinstance(q.get("used"), int) and q["used"] + len(FINMIND_DATASETS) <= min(QUOTA_CAP, q["limit"] - 50))
    for name, params in FINMIND_DATASETS:
        if not ok:
            report[name] = {"skipped": "no token or shared quota insufficient"}
            continue
        p = {"dataset": name, **params}
        st, b = http(FINMIND + "?" + urllib.parse.urlencode(p), {"Authorization": "Bearer " + token}, 120)
        info = {"http": st, "bytes": len(b), "sha256": sha(b)}
        try:
            j = json.loads(b)
            info.update({"status": j.get("status"), "msg": str(j.get("msg"))[:200], "rows": len(j.get("data") or [])})
        except ValueError:
            info["parse"] = "not json"
        if st == 200:
            (sup / f"finmind_{name}.json").write_bytes(b)
        report[name] = info
        log(f"FinMind {name}: {info}")
        time.sleep(1)
    report["finmind_quota_after"] = quota(token) if token else None
    for name, url in OPENAPI:
        st, b = http(url)
        info = {"url": url, "http": st, "bytes": len(b), "sha256": sha(b)}
        if st == 200:
            (sup / f"{name}.json").write_bytes(b)
        report[name] = info
        log(f"OpenAPI {name}: http {st}, {len(b)} bytes")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    logs = []

    def log(s):
        print(s, flush=True)
        logs.append(s)

    manifest = {"stock": build_stock(out, log), "supplementary": build_supplementary(out, log)}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1, default=str))
    print(json.dumps({k: v for k, v in manifest["stock"].items() if k != "archives"}, default=str))


if __name__ == "__main__":
    main()
