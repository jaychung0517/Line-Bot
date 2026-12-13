"""台股大盤研究第五輪：底部訊號與融資計畫（規格 2026-12-03-index-round5-design）。

底部訊號（止跌確認後才進場）：
  ("dd", X)：加權指數從一年高點跌 ≥ X% → 站回 EMA20 進場
  ("ema200", X)：跌破 EMA200 超過 X% → 站回 EMA60 進場
  ("dev60", X)：低於 EMA60 超過 X% → 站回 EMA20 進場
出場：收盤回到進場時的一年高點（前高），或跌破這次下跌的最低收盤。
"""
import numpy as np
import pandas as pd

from research_index.margin import MarginTerms
from research_index.strategies import indicators
from research_index.strategies4 import b_lever_vol, exposure_of

KINDS = [("dd", 15), ("dd", 20), ("dd", 25), ("dd", 30), ("ema200", 5), ("dev60", 10)]
KIND_TXT = {"dd": "一年高點跌≥{}%→站回EMA20", "ema200": "跌破EMA200超過{}%→站回EMA60",
            "dev60": "低於EMA60超過{}%→站回EMA20"}


def bottom_episodes(f, kind="dd", x=20):
    ind = indicators(f)
    c = ind["close"].to_numpy()
    hi = pd.Series(c).rolling(252, min_periods=1).max().to_numpy()
    if kind == "dd":
        cond, conf = c <= hi * (1 - x / 100), ind["ema20"].to_numpy()
    elif kind == "ema200":
        cond, conf = c < ind["ema200"].to_numpy() * (1 - x / 100), ind["ema60"].to_numpy()
    elif kind == "dev60":
        cond, conf = ind["dev60"].to_numpy() <= -x, ind["ema20"].to_numpy()
    else:
        raise ValueError(kind)
    on = np.zeros(len(c), bool)
    armed = inpos = False
    low = peak = np.nan
    for i in range(len(c)):
        if inpos:
            if c[i] >= peak or c[i] < low:
                inpos = armed = False
        elif armed:
            low = min(low, c[i])
            if c[i] > conf[i]:
                inpos, peak = True, hi[i]
        if not inpos and not armed and cond[i]:
            armed, low = True, c[i]
        on[i] = inpos
    return on


def _flags(y):
    return np.r_[False, np.abs(np.diff(y)) > 1e-12]


def m1_plan(f, kind="dd", x=20, y=0.5):
    on = bottom_episodes(f, kind, x)
    yy = np.where(on, y, 0.0)
    return pd.DataFrame({"base": 1.0, "y": yy}), _flags(yy)


def m1_switch(f, kind="dd", x=20, y=0.5, fund=MarginTerms().fund):
    """同訊號不融資：賣 0050 換正 2，曝險與融資版相同（1 ＋ (2 − fund) × y，上限 2 倍）。"""
    on = bottom_episodes(f, kind, x)
    e = min(1 + (2 - fund) * y, 2.0)
    wl2 = np.where(on, e - 1, 0.0)
    t = pd.DataFrame({"w_50": 1 - wl2, "w_l2": wl2, "w_cash": 0.0, "w_tx": 0.0})
    return t, _flags(wl2)


def m2_plan(f, target=20.0, cap=2.0, thresh=0.2, fund=MarginTerms().fund):
    """B＋I 用融資：曝險由第四輪 I 決定，超過 1 倍的部分用融資正 2（y ＝ (曝險 − 1) ÷ (2 − fund)）。"""
    t, _ = b_lever_vol(f, target, cap, thresh, "l2")
    e = exposure_of(t)
    base = (e > 0).astype(float)
    y = np.where(e > 1, (e - 1) / (2 - fund), 0.0)
    plan = pd.DataFrame({"base": base, "y": y})
    return plan, _flags(base) | _flags(y)


def _b_state(f):
    from research_index.strategies import _above_state
    return _above_state(indicators(f), 60, 0.02)


def m3_plan(f, kind="ema200", x=5, y=0.5):
    """B 核心＋底部融資：平常照 B（0050 或現金）；底部訊號成立且 B 持有時融資加碼，B 出場時一起出場。"""
    b = _b_state(f)
    on = bottom_episodes(f, kind, x) & b
    yy = np.where(on, y, 0.0)
    base = b.astype(float)
    return pd.DataFrame({"base": base, "y": yy}), _flags(base) | _flags(yy)


def m3_switch(f, kind="ema200", x=5, y=0.5, fund=MarginTerms().fund):
    b = _b_state(f)
    on = bottom_episodes(f, kind, x) & b
    e = min(1 + (2 - fund) * y, 2.0)
    wl2 = np.where(on, e - 1, 0.0)
    w50 = np.where(b, 1 - wl2, 0.0)
    t = pd.DataFrame({"w_50": w50, "w_l2": wl2, "w_cash": 1 - w50 - wl2, "w_tx": 0.0})
    return t, _flags(w50) | _flags(wl2)
