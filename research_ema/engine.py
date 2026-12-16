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


# ---------------- Single-instrument two-leg simulator (design §4.3–4.6) ----------------
from dataclasses import dataclass

ACTIVATE = 0.10          # short leg's trailing stop arms at +10%
LIMIT_UP, LIMIT_DN = 1.095, 0.905
RE_PULL, RE_TRIG = 0.01, 0.02


@dataclass(frozen=True)
class Costs:
    fee: float
    sell_tax: float = 0.0
    borrow: float = 0.0
    slip_ticks: int = 0
    fut: float = 0.0


@dataclass(frozen=True)
class Rules:
    mode: str = "both"             # both | long | short
    giveback: str = "base"         # base | step
    price_limit: bool = True
    cash_rate: float = 0.01
    margin_interest: bool = False  # TX: leg equity always earns interest


@dataclass
class Bars:
    date: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    sc: np.ndarray
    sh: np.ndarray
    sl: np.ndarray
    tick: np.ndarray
    can_enter: np.ndarray
    roll: np.ndarray


def giveback_ratio(peak_gain: float, scheme: str) -> float:
    if scheme == "step":
        return 0.20 if peak_gain >= 0.25 else 0.25 if peak_gain >= 0.20 else 0.30
    return 0.30


class _Leg:
    def __init__(self, name):
        self.name, self.side, self.units, self.eff, self.px, self.cash = name, 0, 0.0, 0.0, 0.0, 0.5
        self.i0, self.kind, self.v0, self.best, self.active = 0, "", 0.0, 0.0, False

    def value(self, p):
        return self.cash + self.side * self.units * (p - self.eff) if self.side else self.cash


def simulate(b: Bars, start: int, rules: Rules, costs: Costs, n: int = 23):
    """Returns (equity, in_market, trades); equity is close-to-close net worth from bar start, equity[0]=1."""
    N = len(b.c)
    e = special_ema(b.sc, n)
    bull, bear = confirmations(b.sc, e)
    fl = flips(bull, bear, start)
    allow = {1: rules.mode in ("both", "long"), -1: rules.mode in ("both", "short")}
    legs = [_Leg("hold"), _Leg("swing")]
    hold, swing = legs
    trades = []
    eq, inm = np.empty(N - start), np.zeros(N - start, bool)
    pend_tgt = pend_re = wait = pulled = None

    def fillable(t, buy):
        if not rules.price_limit or t == 0:
            return True
        return b.o[t] < b.c[t - 1] * LIMIT_UP if buy else b.o[t] > b.c[t - 1] * LIMIT_DN

    def enter(leg, side, px, t, kind):
        v = leg.value(px)
        leg.eff = px + side * costs.slip_ticks * b.tick[t]
        leg.units = v / leg.eff
        rate = costs.fee + costs.fut + (costs.sell_tax + costs.borrow if side < 0 else 0.0)
        leg.cash = v - v * rate
        leg.side, leg.px, leg.i0, leg.kind, leg.v0, leg.best, leg.active = side, px, t, kind, v, px, False

    def leave(leg, px, t, reason):
        s = leg.side
        x = px - s * costs.slip_ticks * b.tick[t]
        rate = costs.fee + costs.fut + (costs.sell_tax if s > 0 else 0.0)
        leg.cash += s * leg.units * (x - leg.eff) - leg.units * x * rate
        trades.append({"leg": leg.name, "kind": leg.kind, "side": s, "entry_date": b.date[leg.i0],
                       "exit_date": b.date[t], "entry_px": leg.px, "exit_px": px,
                       "net_pct": (leg.cash / leg.v0 - 1) * 100, "bars": t - leg.i0, "reason": reason})
        leg.side, leg.units = 0, 0.0

    for t in range(start, N):
        if t > start:
            for leg in legs:                                   # 1. interest, roll cost
                if leg.side == 0 or rules.margin_interest:
                    leg.cash *= 1 + rules.cash_rate / 252
                if leg.side and b.roll[t] and costs.fut:
                    leg.cash -= 2 * costs.fut * leg.units * b.c[t - 1]
            if pend_tgt is not None:                           # 2. fill pending orders at the open
                need = [lg for lg in legs if lg.side != pend_tgt]
                buy = pend_tgt > 0 or any(lg.side < 0 for lg in need)
                if not need:
                    pend_tgt = None
                elif fillable(t, buy):
                    for lg in need:
                        if lg.side:
                            leave(lg, b.o[t], t, "flip")
                        if pend_tgt:
                            enter(lg, pend_tgt, b.o[t], t, "first")
                    pend_tgt = None
            elif pend_re is not None and swing.side == 0 and fillable(t, pend_re > 0):
                enter(swing, pend_re, b.o[t], t, "reentry")
                pend_re = None
            s = swing.side                                     # 3. short-leg trailing exit
            if s and swing.active and fillable(t, s < 0):
                g = giveback_ratio(s * (swing.best - swing.px) / swing.px, rules.giveback)
                trail = swing.px + s * (1 - g) * (swing.best - swing.px)
                if s * (b.o[t] - trail) <= 0:
                    leave(swing, b.o[t], t, "trail")
                elif (b.l[t] if s > 0 else b.h[t]) * s <= trail * s:
                    leave(swing, trail, t, "trail")
                if swing.side == 0:
                    wait, pulled = s, None
            if swing.side:
                s = swing.side
                swing.best = max(swing.best, b.h[t]) if s > 0 else min(swing.best, b.l[t])
                if not swing.active and s * (swing.best - swing.px * (1 + s * ACTIVATE)) >= -1e-12:
                    swing.active = True
        inm[t - start] = any(lg.side for lg in legs)
        f = fl[t]                                              # 4. close: flips, re-entry, mark to market
        if f:
            pend_tgt = f if allow[f] and b.can_enter[t] else 0
            pend_re = wait = pulled = None
        if wait is not None and swing.side == 0 and pend_re is None:
            s = wait
            if pulled is not None and t > pulled and s * (b.sc[t] - e[t] * (1 + s * RE_TRIG)) >= 0:
                if b.can_enter[t]:
                    pend_re, wait, pulled = s, None, None
            if wait is not None and pulled is None and s * (e[t] * (1 + s * RE_PULL) - (b.sl[t] if s > 0 else b.sh[t])) >= 0:
                pulled = t
        if t == N - 1:
            for lg in legs:
                if lg.side:
                    leave(lg, b.c[t], t, "end")
        eq[t - start] = sum(lg.value(b.c[t]) for lg in legs)
    return eq, inm, trades


# ---------------- Metrics and buy-and-hold (design §5.3, §8) ----------------
import pandas as pd


def buy_hold(b: Bars, start: int, costs: Costs) -> np.ndarray:
    """Cash at bar start, buy at the next bar's open, sell at the last close (costs on both sides)."""
    N = len(b.c)
    eq = np.ones(N - start)
    if N - start < 2:
        return eq
    eff = b.o[start + 1] + costs.slip_ticks * b.tick[start + 1]
    units, cash = 1 / eff, 1 - (costs.fee + costs.fut)
    eq[1:] = cash + units * (b.c[start + 1:] - eff)
    x = b.c[-1] - costs.slip_ticks * b.tick[-1]
    eq[-1] = cash + units * (x - eff) - units * x * (costs.fee + costs.fut + costs.sell_tax)
    return eq


def curve_metrics(dates, equity, in_market=None) -> dict:
    eq = np.asarray(equity, float)
    days = (pd.Timestamp(str(dates[-1])) - pd.Timestamp(str(dates[0]))).days
    years = days / 365.25
    cagr = (eq[-1] / eq[0]) ** (1 / years) - 1 if eq[-1] > 0 and years > 0 else -1.0
    peak = np.maximum.accumulate(eq)
    mdd = float(np.min(eq / peak - 1))
    return {"cagr": float(cagr), "mdd": mdd, "mar": cagr / abs(mdd) if mdd < 0 else np.nan, "final": float(eq[-1]),
            "exposure": float(np.mean(in_market)) if in_market is not None else np.nan, "years": years}


def yearly_returns(dates, equity) -> dict:
    s = pd.Series(np.asarray(equity, float), index=pd.Index(dates).str[:4])
    last = s.groupby(level=0).last()
    prev = last.shift().fillna(s.iloc[0])
    return {y: float(v) for y, v in (last / prev - 1).items()}


def trade_stats(trades: pd.DataFrame) -> dict:
    r = trades["net_pct"].to_numpy(float)
    if len(r) == 0:
        return {"n": 0, "win": np.nan, "mean": np.nan, "median": np.nan, "payoff": np.nan, "pf": np.nan, "bars": np.nan}
    w, lo = r[r > 0], r[r <= 0]
    return {"n": len(r), "win": float(np.mean(r > 0)), "mean": float(r.mean()), "median": float(np.median(r)),
            "payoff": float(w.mean() / abs(lo.mean())) if len(w) and len(lo) and lo.mean() < 0 else np.nan,
            "pf": float(w.sum() / abs(lo.sum())) if lo.sum() < 0 else np.nan, "bars": float(trades["bars"].mean())}
