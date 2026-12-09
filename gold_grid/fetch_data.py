"""下載黃金 1 分 K 歷史資料。

來源：
- OKX 公開 API，XAU-USDT-SWAP（追蹤現貨金價的永續合約），1 分 K，
  /api/v5/market/history-candles 每次 100 根，用 after 參數往回翻頁。
- FinMind GoldPrice（5 分鐘國際金價，長期資料），經環境代理授權。

用法：
    python -m gold_grid.fetch_data okx --days 365
    python -m gold_grid.fetch_data finmind --start 2020-01-01
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd
import requests

DATA_DIR = Path(__file__).resolve().parent / "data"
OKX_URL = "https://www.okx.com/api/v5/market/history-candles"
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"


def fetch_okx_backfill(inst_id: str, days: int, pause: float) -> pd.DataFrame:
    """第一次下載：從現在一路往回翻到 days 天前或沒有資料為止。"""
    out_path = DATA_DIR / f"okx_{inst_id}_1m.parquet"
    stop_ms = int((time.time() - days * 86400) * 1000)
    session = requests.Session()
    rows: list[list[str]] = []
    after = None
    while True:
        params = {"instId": inst_id, "bar": "1m", "limit": "100"}
        if after is not None:
            params["after"] = str(after)
        for attempt in range(6):
            r = session.get(OKX_URL, params=params, timeout=20)
            js = r.json() if r.status_code == 200 else {"code": str(r.status_code)}
            if js.get("code") == "0":
                break
            time.sleep(2 * (attempt + 1))
        else:
            raise RuntimeError(f"OKX failed: {js}")
        data = js["data"]
        if not data:
            break
        rows.extend(data)
        after = int(data[-1][0])
        if after <= stop_ms:
            break
        if len(rows) % 10000 == 0:
            print(f"  ...{pd.Timestamp(after, unit='ms')} rows={len(rows)}", flush=True)
            # 中途存檔，避免中斷時全部重來
            _save(rows, out_path)
        time.sleep(pause)
    df = _save(rows, out_path)
    print(f"OKX {inst_id}: {len(df)} bars {df.ts.min()} ~ {df.ts.max()} -> {out_path}")
    return df


def _save(rows: list[list[str]], out_path: Path) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "vol", "vol_ccy", "vol_quote", "confirm"])
    df["ts"] = pd.to_datetime(df["ts"].astype("int64"), unit="ms", utc=True)
    for c in ["open", "high", "low", "close", "vol"]:
        df[c] = df[c].astype(float)
    df = df[["ts", "open", "high", "low", "close", "vol"]].drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_path, index=False)
    return df


def fetch_finmind(start: str, end: str | None = None) -> pd.DataFrame:
    """FinMind GoldPrice：5 分鐘國際金價（只有 Price 欄）。按月分段抓。"""
    end = end or pd.Timestamp.utcnow().strftime("%Y-%m-%d")
    out_path = DATA_DIR / "finmind_gold_5m.parquet"
    frames = []
    for s in pd.date_range(start, end, freq="MS"):
        e = min(s + pd.offsets.MonthEnd(0), pd.Timestamp(end))
        r = requests.get(FINMIND_URL, params={"dataset": "GoldPrice", "start_date": s.strftime("%Y-%m-%d"),
                                              "end_date": e.strftime("%Y-%m-%d")}, timeout=60)
        r.raise_for_status()
        js = r.json()
        if js.get("data"):
            frames.append(pd.DataFrame(js["data"]))
        print(f"  {s:%Y-%m}: {len(js.get('data', []))}", flush=True)
        time.sleep(0.3)
    df = pd.concat(frames).rename(columns={"Price": "price", "date": "ts"})
    df["ts"] = pd.to_datetime(df["ts"])
    df = df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    df.to_parquet(out_path, index=False)
    print(f"FinMind: {len(df)} rows {df.ts.min()} ~ {df.ts.max()} -> {out_path}")
    return df


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="src", required=True)
    o = sub.add_parser("okx")
    o.add_argument("--inst", default="XAU-USDT-SWAP")
    o.add_argument("--days", type=int, default=365)
    o.add_argument("--pause", type=float, default=0.12)
    f = sub.add_parser("finmind")
    f.add_argument("--start", default="2020-01-01")
    f.add_argument("--end", default=None)
    a = ap.parse_args()
    if a.src == "okx":
        fetch_okx_backfill(a.inst, a.days, a.pause)
    else:
        fetch_finmind(a.start, a.end)


if __name__ == "__main__":
    main()
