"""第八輪通用引擎：任意資產數的權重 → 日報酬。權重每列為 T 日收盤（或台股開盤前已知資訊）決定的目標，只在目標改變時交易。

fill：close0＝T 收盤、open1＝T+1 開盤、close1＝T+1 收盤、half＝一半 T 收盤一半 T+1 開盤。
"""
import numba as nb
import numpy as np
import pandas as pd

from research_index.r7.core import BUY, SELL, stats

FILL = {"close1": 0, "open1": 1, "close0": 2}


@nb.njit(cache=True)
def _sim(Ron, Rid, rc, W, flag, buy, sell, w0, fill):
    n, A = W.shape
    h = w0.copy()
    c = 1.0 - h.sum()
    eq = np.ones(n)
    turn = np.zeros(n)
    for t in range(1, n):
        c *= 1 + rc[t]
        j = t if fill == 2 else t - 1
        do = flag[j]
        for a in range(A):
            h[a] *= 1 + Ron[t, a]
        if fill != 1:
            for a in range(A):
                h[a] *= 1 + Rid[t, a]
        if do:
            V = h.sum() + c
            Vn = V
            for _ in range(8):
                cost = 0.0
                for a in range(A):
                    d = W[j, a] * Vn - h[a]
                    cost += d * buy[a] if d > 0 else -d * sell[a]
                Vn = V - cost
            q = 0.0
            for a in range(A):
                q += abs(W[j, a] * Vn - h[a])
                h[a] = W[j, a] * Vn
            c = Vn - h.sum()
            turn[t] = q / V
        if fill == 1:
            for a in range(A):
                h[a] *= 1 + Rid[t, a]
        eq[t] = h.sum() + c
    return eq, turn


def run8(Ron, Rid, rc, W, start, fill="open1", slip=0.0, buy=BUY[0], sell=SELL[0], flag=None):
    if fill == "half":
        a, ta = run8(Ron, Rid, rc, W, start, "close0", slip, buy, sell, flag)
        b, tb = run8(Ron, Rid, rc, W, start, "open1", slip, buy, sell, flag)
        return (a + b) / 2, (ta + tb) / 2
    A = W.shape[1]
    b, s = np.full(A, buy + slip), np.full(A, sell + slip)
    f = np.r_[False, np.abs(np.diff(W, axis=0)).sum(1) > 1e-9] if flag is None else flag
    w0 = np.zeros(A)
    w0[0] = 1.0
    eq, turn = _sim(Ron[start:], Rid[start:], rc[start:], np.ascontiguousarray(W[start:]), f[start:], b, s, w0, FILL[fill])
    return np.r_[0.0, eq[1:] / eq[:-1] - 1], turn


def etf_w(e):
    e = np.clip(np.asarray(e, float), 0, 2)
    return np.column_stack([np.where(e > 1, 2 - e, e), np.clip(e - 1, 0, 1)])


def show(r, d, turn=None, a="2006", b="2099"):
    k = (d >= a) & (d < b)
    s = stats(r[k], d[k], None if turn is None else turn[k])
    return {q: round(float(s[q]), 2) for q in ("cagr", "mdd", "pf_m", "worst_y", "sharpe", "mar") + (("tpy",) if turn is not None else ())}


def boot_p(r1, r0, block=21, n=5000, seed=1):
    """循環區塊拔靴：對數報酬差的年化 90% 區間與單尾 p（差 ≤ 0 的機率，置中後）。"""
    x = np.log1p(r1) - np.log1p(r0)
    N = len(x)
    g = np.random.default_rng(seed)
    cs = np.r_[0, np.cumsum(np.r_[x, x])]
    k = int(np.ceil(N / block))
    st = g.integers(0, N, (n, k))
    m = (cs[st + block] - cs[st]).sum(1) / (k * block)
    mu = x.mean()
    return mu * 25200, np.quantile(m, .05) * 25200, np.quantile(m, .95) * 25200, float((m - mu >= mu).mean())
