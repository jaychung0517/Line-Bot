"""載入 1 分 K 並只保留現貨黃金的交易時段。

OKX 永續合約 24/7 交易，但 MT5 券商的 XAUUSD 在週末與每日 1 小時休市沒有報價。
指標應該只用券商圖表上看得到的 K 棒來算，所以先濾掉這些時段：
- 週五 17:00（紐約時間）至週日 18:00 休市
- 每日 17:00～18:00（紐約時間）休市
用紐約時區判斷，自動處理夏令時間。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_FILE = DATA_DIR / "okx_XAU-USDT-SWAP_1m.parquet"


def spot_session_mask(ts: pd.DatetimeIndex) -> pd.Series:
    ny = ts.tz_convert("America/New_York")
    wd, hr = ny.weekday, ny.hour
    closed = ((wd == 4) & (hr >= 17)) | (wd == 5) | ((wd == 6) & (hr < 18)) | (hr == 17)
    return pd.Series(~closed, index=ts)


def load_bars(path: Path | str = DEFAULT_FILE, start: str | None = None, end: str | None = None,
              spot_hours_only: bool = True) -> pd.DataFrame:
    df = pd.read_parquet(path)
    df = df.set_index("ts").sort_index()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    if start:
        df = df[df.index >= pd.Timestamp(start, tz="UTC")]
    if end:
        df = df[df.index < pd.Timestamp(end, tz="UTC")]
    if spot_hours_only:
        df = df[spot_session_mask(df.index).to_numpy()]
    return df[["open", "high", "low", "close"]].astype(float)
