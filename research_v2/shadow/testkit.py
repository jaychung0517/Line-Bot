"""影子掃描測試用合成資料。"""
import numpy as np
import pandas as pd

from research_v2.qa_rules import tick_of


def snap(x):
    x = np.asarray(x, float)
    t = tick_of(x)
    return np.round(x / t) * t


def frame(closes, dates, spike_at=None, vol=2_000_000, spike_mult=3.0, red=True):
    c = snap(closes)
    o = c.copy()
    v = np.full(len(c), vol, dtype=float)
    if spike_at is not None:
        v[spike_at] = vol * spike_mult
        if red:
            o[spike_at] = snap(c[spike_at] * 0.98)
    h = snap(np.maximum(o, c) * 1.003)
    l = snap(np.minimum(o, c) * 0.997)
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v}, index=pd.DatetimeIndex(dates))


def dates(n, start="2025-06-02"):
    return pd.bdate_range(start, periods=n)


def trend(n, start, daily):
    return start * np.cumprod(np.full(n, 1 + daily))
