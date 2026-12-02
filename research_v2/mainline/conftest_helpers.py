"""合成資料工具（僅供測試）。"""
import numpy as np
import pandas as pd


def bars(code, closes, start="2020-01-01", vol=2_000_000, opens=None, highs=None, lows=None, vols=None):
    d = pd.bdate_range(start, periods=len(closes)).strftime("%Y-%m-%d")
    c = np.array(closes, float)
    o = c.copy() if opens is None else np.array(opens, float)
    h = np.maximum(o, c) if highs is None else np.array(highs, float)
    l = np.minimum(o, c) if lows is None else np.array(lows, float)
    v = np.full(len(c), vol, dtype="int64") if vols is None else np.array(vols, dtype="int64")
    return pd.DataFrame({"code": code, "date": list(d), "open": o, "high": h, "low": l, "close": c,
                         "volume": v, "money": (c * v).astype("int64")})
