"""美股大盤研究：原始資料下載（FinMind USStockPrice、FRED 3 個月國庫券利率）。

原始回應原封不動存檔並記錄 SHA256（manifest.json），不提交 GitHub（FinMind 授權資料）。
用法：python -m research_us.fetch --out RAW_DIR [--end YYYY-MM-DD]
規格：docs/superpowers/specs/2026-12-10-us-index-research-design.md §4
"""
import argparse
import datetime
import hashlib
import io
import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

API = ("https://api.finmindtrade.com/api/v4/data?dataset=USStockPrice&data_id={id}"
       "&start_date=1990-01-01&end_date={end}")
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3"
TICKERS = ["^GSPC", "SPY", "QQQ", "SSO", "UPRO", "QLD", "TQQQ", "^VIX"]


def _save(out: Path, name: str, url: str, raw: bytes, rows: int, first, last, man: dict):
    (out / name).write_bytes(raw)
    man["files"][name] = {"url": url, "sha256": hashlib.sha256(raw).hexdigest(), "rows": rows,
                          "first": first, "last": last}
    print(name, rows, first, last)


def fetch(out: Path, end: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    man = {"fetched_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"), "end_date": end,
           "files": {}}
    for sid in TICKERS:
        url = API.format(id=sid, end=end)
        raw = urllib.request.urlopen(url, timeout=120).read()
        body = json.loads(raw)
        if body.get("status") != 200 or not body.get("data"):
            raise RuntimeError(f"{sid}: {body.get('msg')}")
        d = body["data"]
        _save(out, f"USStockPrice_{sid}.json", url, raw, len(d), d[0]["date"], d[-1]["date"], man)
        time.sleep(2)
    raw = urllib.request.urlopen(FRED, timeout=120).read()
    f = pd.read_csv(io.BytesIO(raw))
    _save(out, "FRED_DTB3.csv", FRED, raw, len(f), str(f.iloc[0, 0]), str(f.iloc[-1, 0]), man)
    (out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    return man


def load_raw(raw: Path) -> dict[str, pd.DataFrame]:
    """讀已下載的原始檔（不連網）。股價表：date, close, adj；DTB3：date, rate（年利率 %，缺值為 NaN）。"""
    raw = Path(raw)
    out = {}
    for sid in TICKERS:
        p = raw / f"USStockPrice_{sid}.json"
        if not p.exists():
            continue
        d = pd.DataFrame(json.loads(p.read_text())["data"])
        out[sid] = pd.DataFrame({"date": d["date"].astype(str), "close": d["Close"].astype(float),
                                 "adj": d["Adj_Close"].astype(float)}).sort_values("date").reset_index(drop=True)
    p = raw / "FRED_DTB3.csv"
    if p.exists():
        f = pd.read_csv(p, na_values=["."])
        out["DTB3"] = pd.DataFrame({"date": f.iloc[:, 0].astype(str), "rate": f.iloc[:, 1].astype(float)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--end", default=datetime.date.today().isoformat())
    a = ap.parse_args()
    fetch(Path(a.out), a.end)


if __name__ == "__main__":
    main()
