"""台股大盤研究第三輪：由市場條件決定何時調整（規格 2026-12-02-index-round3-design）。

F event_vol_trend：每日算應有曝險（目標波動 ÷ 實際波動，0～cap），只在與目前曝險差 ≥ 門檻或站上／跌破趨勢均線時調整。
G regime_ladder：趨勢 × 波動分成數個市況，只有市況改變時調整。
載具：l2（0050＋正 2）或 tx（0050＋現金保證金＋台指期名目）。
"""
import numpy as np
import pandas as pd

from research_index.strategies import _above_state, indicators


def realized_vol(close: pd.Series, kind: str) -> pd.Series:
    r = close.astype(float).pct_change()
    if kind == "20d":
        v = r.rolling(20).std()
    elif kind == "60d":
        v = r.rolling(60).std()
    elif kind == "ewma":
        v = np.sqrt((r ** 2).ewm(alpha=0.06, adjust=False).mean())
    else:
        raise ValueError(kind)
    return v * np.sqrt(252) * 100


def weights_from_exposure(e: float, vehicle: str = "l2") -> list:
    """回傳 [w_50, w_l2, w_cash, w_tx]。"""
    e = float(max(e, 0.0))
    if e <= 1:
        return [e, 0.0, 1 - e, 0.0]
    if vehicle == "l2":
        return [2 - e, e - 1, 0.0, 0.0]
    return [2 - e, 0.0, e - 1, 2 * (e - 1)]


def _frame(rows):
    return pd.DataFrame(rows, columns=["w_50", "w_l2", "w_cash", "w_tx"])


def event_vol_trend(f, ema=120, band=0.0, target=20.0, vol_kind="20d", thresh=0.2, cap=2.0, vehicle="l2"):
    ind = indicators(f)
    above = _above_state(ind, ema, band)
    vol = realized_vol(f["taiex_close"], vol_kind).to_numpy()
    want = np.clip(target / vol, 0, cap)
    want = np.where(np.isfinite(want), want, 1.0)
    n = len(f)
    cur, rows, trade = 1.0, [], np.zeros(n, bool)
    for i in range(n):
        goal = want[i] if above[i] else 0.0
        flip = i > 0 and above[i] != above[i - 1]
        if i > 0 and (flip or abs(goal - cur) >= thresh - 1e-12) and abs(goal - cur) > 1e-12:
            cur = goal
            trade[i] = True
        rows.append(weights_from_exposure(cur, vehicle))
    return _frame(rows), trade


def regime_ladder(f, ema=120, band=0.0, lo=15.0, hi=25.0, max_lev=2.0, below=0.0, vehicle="l2", hyst=2.0,
                  vol_kind="20d"):
    """市況：0＝均線之下（曝險 below）；之上再依波動分 低（max_lev）／一般（1）／高（0.5）。
    波動分界進出各留 hyst 個百分點緩衝。"""
    ind = indicators(f)
    above = _above_state(ind, ema, band)
    vol = realized_vol(f["taiex_close"], vol_kind).to_numpy()
    n = len(f)
    vreg = 1                                              # 0 低、1 一般、2 高
    rows, trade, prev = [], np.zeros(n, bool), None
    for i in range(n):
        v = vol[i]
        if np.isfinite(v):
            if vreg == 1:
                vreg = 0 if v < lo - hyst else (2 if v > hi + hyst else 1)
            elif vreg == 0 and v > lo + hyst:
                vreg = 2 if v > hi + hyst else 1
            elif vreg == 2 and v < hi - hyst:
                vreg = 0 if v < lo - hyst else 1
        state = (0, None) if not above[i] else (1, vreg)
        e = below if not above[i] else {0: max_lev, 1: 1.0, 2: 0.5}[vreg]
        if prev is not None and state != prev:
            trade[i] = True
        prev = state
        rows.append(weights_from_exposure(e, vehicle))
    t = _frame(rows)
    return t, trade


def lever_episodes(curve: pd.DataFrame) -> pd.DataFrame:
    """曝險 > 1 倍（持有正 2 或期貨）的每一段：從開始當日權益到結束後第一日權益的組合報酬。"""
    lev = ((curve["w_l2"] > 1e-9) | (curve["w_tx"] > 1e-9)).to_numpy()
    eq = curve["equity"].to_numpy(float)
    d = curve["date"].to_numpy()
    rows, i, n = [], 0, len(lev)
    while i < n:
        if lev[i]:
            j = i
            while j + 1 < n and lev[j + 1]:
                j += 1
            k = min(j + 1, n - 1)
            rows.append({"start": d[i], "end": d[k], "days": int(k - i), "ret": eq[k] / eq[i] - 1})
            i = j + 1
        else:
            i += 1
    return pd.DataFrame(rows, columns=["start", "end", "days", "ret"])
