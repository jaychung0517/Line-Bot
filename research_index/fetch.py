"""台股大盤研究：原始資料下載（FinMind 公開 API，不需金鑰；每個序列一次請求）。

原始回應原封不動存檔並記錄 SHA256（manifest.json），不提交 GitHub（FinMind 授權資料），另備份私人 Drive。
用法：python -m research_index.fetch --out RAW_DIR
"""
import argparse
import datetime
import hashlib
import json
import time
import urllib.request
from pathlib import Path

API = "https://api.finmindtrade.com/api/v4/data?dataset={ds}&data_id={id}&start_date={start}&end_date={end}"
SERIES = [("TaiwanStockPrice", "TAIEX", "1999-01-01"), ("TaiwanStockTotalReturnIndex", "TAIEX", "2003-01-01"),
          ("TaiwanStockPrice", "0050", "2003-06-01"), ("TaiwanStockPrice", "00631L", "2014-10-01"),
          ("TaiwanFuturesDaily", "TX", "1998-07-01"), ("TaiwanStockDividendResult", "0050", "2003-06-01"),
          ("TaiwanStockDividendResult", "00631L", "2014-10-01")]


def fetch(out: Path, end: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    man = {"fetched_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"), "end_date": end, "files": {}}
    for ds, sid, start in SERIES:
        url = API.format(ds=ds, id=sid, start=start, end=end)
        raw = urllib.request.urlopen(url, timeout=120).read()
        body = json.loads(raw)
        if body.get("status") != 200:
            raise RuntimeError(f"{ds} {sid}: {body.get('msg')}")
        name = f"{ds}_{sid}.json"
        (out / name).write_bytes(raw)
        rows = body.get("data", [])
        man["files"][name] = {"url": url, "sha256": hashlib.sha256(raw).hexdigest(), "rows": len(rows),
                              "first": rows[0]["date"] if rows else None, "last": rows[-1]["date"] if rows else None}
        print(name, man["files"][name]["rows"], man["files"][name]["first"], man["files"][name]["last"])
        time.sleep(2)
    (out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    return man


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--end", default=datetime.date.today().isoformat())
    a = ap.parse_args()
    fetch(Path(a.out), a.end)


if __name__ == "__main__":
    main()
