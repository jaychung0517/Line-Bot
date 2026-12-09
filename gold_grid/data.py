"""載入 1 分 K 並只保留現貨黃金的交易時段。

OKX 永續合約 24/7 交易，但 MT5 券商的 XAUUSD 在週末與每日 1 小時休市沒有報價。
指標應該只用券商圖表上看得到的 K 棒來算，所以先濾掉這些時段：
- 週五 17:00（紐約時間）至週日 18:00 休市
- 每日 17:00～18:00（紐約時間）休市
用紐約時區判斷，自動處理夏令時間。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_FILE = DATA_DIR / "okx_XAU-USDT-SWAP_1m.parquet"


def spot_session_mask(ts: pd.DatetimeIndex) -> pd.Series:
    ny = ts.tz_convert("America/New_York")
    wd, hr = ny.weekday, ny.hour
    closed = ((wd == 4) & (hr >= 17)) | (wd == 5) | ((wd == 6) & (hr < 18)) | (hr == 17)
    return pd.Series(~closed, index=ts)


SESSION_NAMES = {"asia": "亞洲盤", "europe": "歐洲盤", "us": "美洲盤"}


def session_labels(ts: pd.DatetimeIndex) -> np.ndarray:
    """依當地時間把每根 K 棒標成 asia / europe / us（自動處理各地夏令時間）。

    - 美洲盤：紐約 08:00～17:00（含 08:30 的美國經濟數據與 09:30 美股開盤）
    - 歐洲盤：倫敦 07:00 起，到紐約 08:00 為止
    - 亞洲盤：其餘時間，也就是紐約 18:00 重新開盤到倫敦 07:00
    換成台灣時間，冬令（11～3 月）約為 亞洲 07:00～15:00、歐洲 15:00～21:00、美洲 21:00～06:00；
    夏令各提早 1 小時。
    """
    ny = ts.tz_convert("America/New_York").hour.to_numpy()
    ldn = ts.tz_convert("Europe/London").hour.to_numpy()
    out = np.full(len(ts), "asia", dtype=object)
    out[(ldn >= 7) & (ny < 8)] = "europe"
    out[(ny >= 8) & (ny < 17)] = "us"
    return out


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
