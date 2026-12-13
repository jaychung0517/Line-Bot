"""台股大盤研究第四輪：以 B 趨勢濾網為核心，研究何時加槓桿（規格 2026-12-03-index-round4-design）。

B 核心：加權指數跌破 EMA60 超過 2% → 全現金；站回 EMA60 以上 2% → 100% 0050。只有 B 持有時才考慮加槓桿。
H b_lever_confirm：站上 EMA200 ＋ 站穩 EMA60 連續 N 天 ＋ 近 20 日波動 ≤ V → lever 倍；任一不成立即回 1 倍。
I b_lever_vol：站上 EMA200 時曝險 = 目標波動 ÷ 波動（介於 1 與 cap），變動 ≥ thresh 才調整；跌破 EMA200 回 1 倍。
J b_lever_momentum：站上 EMA200 ＋ 近 60 日漲幅 ≥ M% → lever 倍；60 日漲幅轉負或跌破 EMA200 → 回 1 倍。
"""
import numpy as np
import pandas as pd

from research_index.strategies import _above_state, indicators
from research_index.strategies3 import realized_vol, weights_from_exposure


def exposure_of(t: pd.DataFrame) -> np.ndarray:
    return (t["w_50"] + 2 * t["w_l2"] + t["w_tx"]).to_numpy()


def _b_core(f):
    ind = indicators(f)
    b = _above_state(ind, 60, 0.02)
    c = ind["close"].to_numpy()
    return ind, b, c, c > ind["ema200"].to_numpy()


def _build(expo, vehicle):
    rows = [weights_from_exposure(e, vehicle) for e in expo]
    t = pd.DataFrame(rows, columns=["w_50", "w_l2", "w_cash", "w_tx"])
    tr = np.r_[False, np.abs(np.diff(expo)) > 1e-12]
    return t, tr


def b_lever_confirm(f, n_days=20, vol_cap=18.0, lever=1.5, vehicle="l2"):
    ind, b, c, bull = _b_core(f)
    vol = realized_vol(f["taiex_close"], "20d").to_numpy()
    above60 = c > ind["ema60"].to_numpy()
    run = np.zeros(len(c), int)
    for i in range(len(c)):
        run[i] = (run[i - 1] + 1 if i else 1) if above60[i] else 0
    ok = b & bull & (run >= n_days) & (vol <= vol_cap)
    expo = np.where(~b, 0.0, np.where(ok, lever, 1.0))
    return _build(expo, vehicle)


def b_lever_vol(f, target=25.0, cap=2.0, thresh=0.2, vehicle="l2"):
    ind, b, c, bull = _b_core(f)
    vol = realized_vol(f["taiex_close"], "20d").to_numpy()
    want = np.clip(np.where(np.isfinite(vol), target / np.where(vol > 0, vol, np.nan), 1.0), 1.0, cap)
    want = np.where(np.isfinite(want), want, 1.0)
    expo = np.empty(len(c))
    cur = 1.0
    for i in range(len(c)):
        goal = 0.0 if not b[i] else (want[i] if bull[i] else 1.0)
        regime_change = i > 0 and (b[i] != b[i - 1] or bull[i] != bull[i - 1])
        if regime_change or abs(goal - cur) >= thresh - 1e-12:
            cur = goal
        expo[i] = cur
    return _build(expo, vehicle)


def b_lever_momentum(f, min_ret=5.0, lever=1.5, vehicle="l2"):
    ind, b, c, bull = _b_core(f)
    r60 = (pd.Series(c) / pd.Series(c).shift(60) - 1).to_numpy() * 100
    expo = np.empty(len(c))
    lev = False
    for i in range(len(c)):
        if not (b[i] and bull[i]) or (np.isfinite(r60[i]) and r60[i] < 0):
            lev = False
        elif np.isfinite(r60[i]) and r60[i] >= min_ret:
            lev = True
        expo[i] = 0.0 if not b[i] else (lever if lev else 1.0)
    return _build(expo, vehicle)
