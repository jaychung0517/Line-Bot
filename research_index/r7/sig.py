"""第七輪訊號函式：B＋I＋底部的可調版本與各種候選改良。全部只用 T 日收盤（含）以前可得的資料。"""
import numba as nb
import numpy as np
import pandas as pd


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def rvol(c, n=20):
    return (pd.Series(c).pct_change().rolling(n).std() * np.sqrt(252) * 100).to_numpy()


@nb.njit(cache=True)
def hyst(c, lo, hi, init):
    """收盤 < lo → 出；收盤 > hi → 進。"""
    n = len(c)
    b = np.empty(n, nb.boolean)
    cur = init
    for i in range(n):
        if cur and c[i] < lo[i]:
            cur = False
        elif not cur and c[i] > hi[i]:
            cur = True
        b[i] = cur
    return b


def b_state(c, n=60, dn=0.02, up=0.02):
    e = ema(c, n)
    return hyst(np.asarray(c, float), e * (1 - dn), e * (1 + up), bool(c[0] > e[0]))


@nb.njit(cache=True)
def _step(b, bull, want, base, thresh):
    n = len(b)
    e = np.empty(n)
    cur = 1.0
    for i in range(n):
        goal = 0.0 if not b[i] else (want[i] if bull[i] else base[i])
        reg = i > 0 and (b[i] != b[i - 1] or bull[i] != bull[i - 1])
        if reg or abs(goal - cur) >= thresh - 1e-12:
            cur = goal
        e[i] = cur
    return e


def i_expo(b, bull, vol, target=20., cap=1.5, floor=1.0, thresh=0.2, base=None):
    w = np.where(np.isfinite(vol) & (vol > 0), target / np.where(vol > 0, vol, 1), 1.0)
    w = np.clip(w, floor, cap)
    return _step(b, bull, w, np.ones(len(b)) if base is None else base, thresh)


@nb.njit(cache=True)
def _bottom(c, hi, conf, dd):
    n = len(c)
    on = np.zeros(n, nb.boolean)
    armed = inpos = False
    low = peak = np.nan
    for i in range(n):
        if inpos:
            if c[i] >= peak or c[i] < low:
                inpos = armed = False
        elif armed:
            low = min(low, c[i])
            if c[i] > conf[i]:
                inpos, peak = True, hi[i]
        if not inpos and not armed and c[i] <= hi[i] * (1 - dd / 100):
            armed, low = True, c[i]
        on[i] = inpos
    return on


def bottom(c, dd=25, conf=20, look=252):
    hi = pd.Series(c).rolling(look, min_periods=1).max().to_numpy()
    return _bottom(np.asarray(c, float), hi, ema(c, conf), dd)


def baseline(c, n=60, dn=.02, up=.02, target=20., cap=1.5, dd=25, lev=2., conf=20, bullspan=200, thresh=.2, volc=None):
    b = b_state(c, n, dn, up)
    e = i_expo(b, c > ema(c, bullspan), rvol(c if volc is None else volc), target, cap, thresh=thresh)
    return np.where(bottom(c, dd, conf) & b, np.maximum(e, lev), e)
