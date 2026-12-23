"""獨立重寫：只依交接檔第 2 節文字。狀態機逐日推進，刻意不用 ewm/rolling，避免與參考實作共用同一套函式。"""
import math
import numpy as np
from collections import deque

def sample_sd(xs):
    m = math.fsum(xs) / len(xs)
    return math.sqrt(math.fsum((x - m) ** 2 for x in xs) / (len(xs) - 1))

def signals(close, ks=(2., 2.5, 3.), ws=(60, 120), need=3, cut=.5, floor_lev=2., dd=.25, only=None):
    n = len(close); out = {k: [] for k in ("b", "i", "bottom", "alarm", "e0", "e1", "votes")}
    r = [float("nan")] + [close[t] / close[t-1] - 1 for t in range(1, n)]
    em = {20: close[0], 60: close[0], 200: close[0]}
    hold = close[0] > em[60]; iexp = None; prev = None
    state = "idle"; low = peak = None; al = {(k, w): False for k in ks for w in ws}
    for t, c in enumerate(close):
        if t:
            for s in em:
                a = 2 / (s + 1); em[s] = a * c + (1 - a) * em[s]
        # B
        if hold and c < em[60] * .98: hold = False
        elif not hold and c > em[60] * 1.02: hold = True
        above = c > em[200]
        # I
        if not hold: tgt = 0.
        elif not above: tgt = 1.
        elif t >= 20:
            tgt = min(1.5, max(1., 20 / (sample_sd(r[t-19:t+1]) * math.sqrt(252) * 100)))
        else: tgt = 1.
        if iexp is None or prev != (hold, above) or abs(tgt - iexp) >= .2 - 1e-12: iexp = tgt
        prev = (hold, above)
        # 底部
        yh = max(close[max(0, t-251):t+1])
        if state == "on" and (c >= peak or c < low): state = "idle"
        elif state == "wait":
            low = min(low, c)
            if c > em[20]: state, peak = "on", yh
        if state == "idle" and c <= yh * (1 - dd): state, low = "wait", c
        e0 = max(iexp, floor_lev) if state == "on" and hold else iexp
        # 急跌
        for (k, w) in al:
            if t - 1 >= w and r[t] < -k * sample_sd(r[t-w:t]) and c < em[20]: al[k, w] = True   # σ 用 r[t-w..t-1]
            elif c > em[20]: al[k, w] = False
        v = sum(al.values()); a = v >= need
        for k_, x in zip(out, (hold, iexp, state == "on", a, e0, e0 * cut if a else e0, v)): out[k_].append(x)
    return {k: np.array(v) for k, v in out.items()}
