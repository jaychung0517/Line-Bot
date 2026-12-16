"""Special EMA long/short swing: single-instrument daily simulator and metrics (design §4).

Special EMA (weight 1): K = 1/n, EMA_t = (P_t + (n−1)·EMA_{t−1}) / n, initial value = first close; equivalent to standard EMA(2n−1).
Direction: bull = close ≥ EMA×1.03, or two consecutive closes ≥ EMA×1.01; bear is symmetric (0.97 / 0.99).
"""
import numpy as np

UP3, UP1, DN1, DN3 = 1.03, 1.01, 0.99, 0.97


def special_ema(x: np.ndarray, n: int = 23) -> np.ndarray:
    x = np.asarray(x, float)
    e = np.empty(len(x))
    if len(x):
        e[0] = x[0]
    for t in range(1, len(x)):
        e[t] = (x[t] + (n - 1) * e[t - 1]) / n
    return e


def confirmations(c: np.ndarray, e: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    c, e = np.asarray(c, float), np.asarray(e, float)
    up1, dn1 = c >= e * UP1, c <= e * DN1
    prev_up1 = np.concatenate([[False], up1[:-1]])
    prev_dn1 = np.concatenate([[False], dn1[:-1]])
    bull = (c >= e * UP3) | (up1 & prev_up1)
    bear = (c <= e * DN3) | (dn1 & prev_dn1)
    return bull, bear


def flips(bull: np.ndarray, bear: np.ndarray, start: int) -> np.ndarray:
    """Direction state is tracked from bar 0; only flips at t ≥ start are reported (+1 to bull, −1 to bear)."""
    out = np.zeros(len(bull), np.int8)
    state = 0
    for t in range(len(bull)):
        new = 1 if bull[t] else -1 if bear[t] else state
        if new != state:
            state = new
            if t >= start:
                out[t] = new
    return out
