"""從影片截圖反推的黃金 1 分 K 指標。

推導依據（見 gold_grid/research/README.md）：
- 兩張 TradingView 截圖（2026-12-01 22:00、2026-12-04 20:15，UTC+8）對齊 1 分 K 後，
  10 個訊號全部重現，停利點狀線 10 個點的平均誤差 0.11 美元。

規則：
1. 方向翻轉（(1) 號訊號）：RSI(flip_len) 下穿 flip_level → 翻多並發 (1)buy；
   上穿 100-flip_level → 翻空並發 (1)sell。已經是同方向就不重複發。
2. 加碼（(2)(3)(4)… 號訊號）：方向為多時 RSI(add_len) 下穿 add_level 發 buy；
   方向為空時 RSI(add_len) 上穿 100-add_level 發 sell。
3. 停利線：每次出訊號時，取當根 SMA(tp_len)，之後固定不動，直到下一個同方向訊號或價格碰到它。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class IndicatorParams:
    flip_len: int = 9
    flip_level: float = 40.0
    add_len: int = 10
    add_level: float = 28.0
    tp_len: int = 14


def rsi(close: pd.Series, n: int) -> pd.Series:
    """Wilder RSI（與 TradingView ta.rsi 相同的 RMA 平滑）。"""
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn
    out = 100 - 100 / (1 + rs)
    out[dn == 0] = 100.0
    return out


def _cross_under(a: np.ndarray, level: float) -> np.ndarray:
    prev = np.r_[np.nan, a[:-1]]
    return (a < level) & (prev >= level)


def _cross_over(a: np.ndarray, level: float) -> np.ndarray:
    prev = np.r_[np.nan, a[:-1]]
    return (a > level) & (prev <= level)


def compute_signals(bars: pd.DataFrame, p: IndicatorParams = IndicatorParams()) -> pd.DataFrame:
    """回傳與 bars 同索引的 DataFrame：

    - signal: +1 買、-1 賣、0 無
    - seq: 該方向第幾號訊號（方向翻轉時從 1 重新計）
    - is_flip: 是否為方向翻轉訊號
    - tp_line: 訊號當根的 SMA(tp_len)（只在有訊號的列有值）
    - bias: 當根結束後的多空方向
    """
    close = bars["close"]
    r_flip = rsi(close, p.flip_len).to_numpy()
    r_add = r_flip if p.add_len == p.flip_len else rsi(close, p.add_len).to_numpy()
    fb = _cross_under(r_flip, p.flip_level)
    fs = _cross_over(r_flip, 100 - p.flip_level)
    ab = _cross_under(r_add, p.add_level)
    as_ = _cross_over(r_add, 100 - p.add_level)
    sma = close.rolling(p.tp_len).mean().to_numpy()
    # 指標暖機期間（TradingView 上為 na）不發訊號
    warm = max(p.flip_len, p.add_len, p.tp_len)
    fb[:warm] = fs[:warm] = ab[:warm] = as_[:warm] = False

    n = len(bars)
    signal = np.zeros(n, dtype=np.int8)
    seq = np.zeros(n, dtype=np.int32)
    is_flip = np.zeros(n, dtype=bool)
    bias_arr = np.zeros(n, dtype=np.int8)
    bias = 0
    count = 0
    for i in range(n):
        if fb[i] and bias != 1:
            bias, count = 1, 1
            signal[i], is_flip[i] = 1, True
        elif fs[i] and bias != -1:
            bias, count = -1, 1
            signal[i], is_flip[i] = -1, True
        elif bias == 1 and ab[i]:
            count += 1
            signal[i] = 1
        elif bias == -1 and as_[i]:
            count += 1
            signal[i] = -1
        if signal[i]:
            seq[i] = count
        bias_arr[i] = bias

    out = pd.DataFrame(index=bars.index)
    out["signal"] = signal
    out["seq"] = seq
    out["is_flip"] = is_flip
    out["tp_line"] = np.where(signal != 0, sma, np.nan)
    out["bias"] = bias_arr
    return out
