"""主線 V2：36 種出場模擬與成本（規格 §4.4–§4.6）。

輸入陣列 O/H/L/C 為同一口徑的還原價（呼叫端提供 T 前至少 130 根、T 後至少 40 根）；
i 為事件 T 的索引，T+1 開盤進場。k=1 為進場日，最長 k=40，第 40 日收盤平倉。

成交規則
  停損／目標：開盤 ≤ 停損 → 開盤價；開盤 ≥ 目標 → 開盤價；低 ≤ 停損 → 停損價；高 ≥ 目標 → 目標價；
             同日停損與目標都觸及 → 停損（保守）。
  均線出場：收盤 < EMA → 次日開盤。時間停損：第 3 日收盤 ≤ 進場價 → 第 4 日開盤。
  跌停鎖死（H==L 且相對前收 ≤ −9.5%）無法賣出 → 順延到下一個非鎖死日的開盤。
  進場：T+1 開盤相對 T 收盤 ≥ +9.5% 視為開盤漲停買不到；T+1 無價格視為無成交。
E 系列（E0～E3 × EMA5/10、E4_NONE）包裝 research_backtest.v13_wave_target_then_ema.simulate；
  該引擎不處理跌停鎖死順延；第 40 日仍持有的部位以第 40 日收盤平倉；保守情境滑價以近似扣除。
"""
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from research_backtest.v13_structural_dynamic_r_engine import Entry
from research_backtest.v13_wave_target_then_ema import Bar, ExitHypothesis, confirmed_wave_targets, simulate
from research_v2.labels import FAR_ATR, MAX_ATR, MIN_ATR, swing_low

POST = 40
LIMIT = 0.095


@dataclass(frozen=True)
class Costs:
    fee: float
    tax: float
    slip_ticks: int


COST_MAIN = Costs(0.001425 * 0.28, 0.003, 0)
COST_CONS = Costs(0.001425, 0.003, 1)

_SIMPLE = ([f"H{n}" for n in (1, 3, 5, 10, 20)] + [f"EMA{n}X" for n in (5, 10, 20)]
           + [f"SL{s}_TP{t}" for s in (5, 7, 10) for t in (10, 15, 20, "NONE")]
           + ["TS3_EMA5X", "TS3_EMA10X", "TS3_SL7_TP15"])
_E = [f"{e}_EMA{n}" for e in ("E0", "E1", "E2", "E3") for n in (5, 10)] + ["E4_NONE"]
_STRUCT = ["RT1.5", "RT2", "RT3", "PWH"]
EXIT_IDS = _SIMPLE + _E + _STRUCT


def entry_status(O, H, L, C, i) -> str:
    if i + 1 >= len(O) or not np.isfinite(O[i + 1]) or not np.isfinite(C[i]):
        return "NO_TRADE"
    if O[i + 1] / C[i] - 1 >= LIMIT:
        return "LIMIT_UP_OPEN"
    return "OK"


def _ema(C, n):
    return pd.Series(C).ffill().ewm(span=n, adjust=False).mean().to_numpy()


def _locked_down(O, H, L, C, j):
    return H[j] == L[j] and C[j - 1] > 0 and L[j] / C[j - 1] - 1 <= -LIMIT


def net_pct(buy, sells, costs: Costs, tick: float) -> float:
    """sells：[(fraction, price)]，fraction 合計 1。"""
    b = buy + costs.slip_ticks * tick
    basis = b * (1 + costs.fee)
    proceeds = sum(f * (p - costs.slip_ticks * tick) * (1 - costs.fee - costs.tax) for f, p in sells)
    return (proceeds - basis) / basis * 100


def _path(O, H, L, C, i, *, entry=None, max_hold=POST, k1_open=True, stop=None, target=None, half_target=None,
          trail=None, hold=None, ts3=False, trail_frac=None, atr_trail=None):
    """逐日模擬一筆交易，回傳 (j_exit, sells=[(fraction, price)], reason)。

    k1_open=False 表示進場日不是開盤成交（限價在盤中成交）：進場日不認列開盤價與停利，只檢查停損（保守）。
    價格為 NaN 的日子視為無法成交，所有待執行的出場順延到下一個有效日。
    half_target：達標先賣一半；之後 trail（均線）只用於剩下的一半。
    """
    entry = O[i + 1] if entry is None else entry
    rem, sells, pending, hc = 1.0, [], None, -np.inf
    last = min(len(O) - 1, i + max_hold + 10)

    def done(j, px, why):
        return j, sells + [(rem, px)], why

    for k in range(1, last - i + 1):
        j = i + k
        if not np.isfinite(O[j]):
            if pending is None and (k == hold or k == max_hold):
                pending = "HOLD_DEFERRED" if k == hold else "MAX_HOLD_DEFERRED"
            continue
        locked = _locked_down(O, H, L, C, j)
        if pending is not None:
            if not locked:
                return done(j, O[j], pending)
            continue
        if k > max_hold:
            continue
        intraday_tp = not (k == 1 and not k1_open)
        if k > 1 and stop is not None and O[j] <= stop:
            if locked:
                pending = "STOP_DEFERRED"; continue
            return done(j, O[j], "STOP_GAP_OPEN")
        if k > 1 and target is not None and O[j] >= target:
            return done(j, O[j], "TARGET_GAP_OPEN")
        if k > 1 and half_target is not None and rem == 1.0 and O[j] >= half_target:
            sells.append((0.5, O[j])); rem = 0.5
        if stop is not None and L[j] <= stop:
            if locked:
                pending = "STOP_DEFERRED"; continue
            return done(j, stop, "STOP")
        if intraday_tp and target is not None and H[j] >= target:
            return done(j, target, "TARGET")
        if intraday_tp and half_target is not None and rem == 1.0 and H[j] >= half_target:
            sells.append((0.5, half_target)); rem = 0.5
        if hold is not None and k == hold:
            if locked:
                pending = "HOLD_DEFERRED"; continue
            return done(j, C[j], "HOLD")
        if k == max_hold:
            if locked:
                pending = "MAX_HOLD_DEFERRED"; continue
            return done(j, C[j], "MAX_HOLD")
        hc = max(hc, C[j])
        if trail is not None and C[j] < trail[j] and (half_target is None or rem < 1.0):
            pending = "TRAIL"
        if trail_frac is not None and C[j] < hc * (1 - trail_frac):
            pending = "TRAIL"
        if atr_trail is not None and C[j] < hc - atr_trail:
            pending = "TRAIL"
        if ts3 and k == 3 and C[j] <= entry:
            pending = "TIME_STOP"
    v = [j for j in range(i + 1, last + 1) if np.isfinite(C[j])]
    jl = v[-1] if v else last
    return done(jl, C[jl], "END_OF_DATA")


def _run(O, H, L, C, i, **kw):
    """第一輪介面：單一出場價。回傳 (j_exit, price, reason)。"""
    j, sells, why = _path(O, H, L, C, i, **kw)
    return j, sells[-1][1], why


def structural_stop(O, H, L, C, i):
    """沿用 research_v2/labels.py 的 V1.3 結構停損；回傳 (stop, atr) 或 (None, atr)。"""
    entry = O[i + 1]
    tr = [max(H[j] - L[j], abs(H[j] - C[j - 1]), abs(L[j] - C[j - 1])) for j in range(i - 13, i + 1)]
    A = sum(tr) / 14
    if not A > 0:
        return None, A
    sw = swing_low(L, i)
    anchor = sw if sw is not None else np.nanmin(L[i - 20:i])
    if not 0 < anchor < entry:
        return None, A
    if C[i] > np.nanmax(H[i - 20:i]) and (entry - anchor) / A > FAR_ATR:
        if not 0 < L[i] < entry:
            return None, A
        anchor = L[i]
    r = entry - anchor
    if r < MIN_ATR * A or r > MAX_ATR * A:
        return None, A
    return anchor, A


def _row(xid, status, O, H, L, i, j=None, net=None, reason=None, entry=None):
    if j is None:
        return dict(exit_id=xid, status=status, net_pct=None, days=None, reason=reason, mfe_pct=None, mae_pct=None)
    e = O[i + 1] if entry is None else entry
    return dict(exit_id=xid, status=status, net_pct=float(net), days=int(j - i), reason=reason,
                mfe_pct=float((np.nanmax(H[i + 1:j + 1]) / e - 1) * 100),  # 含整個出場日區間
                mae_pct=float((np.nanmin(L[i + 1:j + 1]) / e - 1) * 100))


def _e_series(O, H, L, C, i, costs, tick, stop, A):
    e5, e10 = _ema(C, 5), _ema(C, 10)
    dates = [f"{k:06d}" for k in range(len(O))]
    asof = [Bar(dates[k], O[k], H[k], L[k], C[k]) for k in range(max(0, i - 80), i + 1)]
    end = min(len(O), i + POST + 1)
    nxt = [Bar(dates[k], O[k], H[k], L[k], C[k], e5[k], e10[k]) for k in range(i + 1, end)]
    spec = Entry(signal_close=C[i], signal_high=H[i], prior_completed_k_low=L[i], pattern_structural_stop=stop,
                 atr14_prior=A, limit_premium=1.0, breakaway_gap_skip=1.0)
    act = {"E0": "immediate", "E1": "first", "E2": "second", "E3": "second", "E4": "never"}
    entry = O[i + 1]
    out = []
    for xid in _E:
        fam = xid.split("_")[0]
        e3 = fam == "E3"
        p = ExitHypothesis(trail_after=act[fam], trail_ema=5 if xid.endswith("EMA5") else 10,
                           sell_first=.25 if e3 else 0.0, sell_second=.25 if e3 else 0.0,
                           breakeven_after_first_partial=e3, tick_size=tick if e3 else None,
                           buy_fee=costs.fee, sell_fee=costs.fee, sell_tax=costs.tax)
        try:
            res = simulate(spec, asof, nxt, p)
        except ValueError as exc:
            out.append(_row(xid, "ERROR", O, H, L, i, reason=str(exc)[:60]))
            continue
        cash = res["realized_cash_per_initial_share"]
        if res["status"] == "SIMULATED_EXIT":
            j = int(res["exit_date"])
            reason = res["reason"]
        elif res["status"] == "RIGHT_CENSORED" and res["reason"] == "NEXT_SESSION_REQUIRED" and end == i + POST + 1:
            j = i + POST
            rem = res["remaining_fraction"]
            cash += rem * ((C[j] - entry) - costs.fee * entry - (costs.fee + costs.tax) * C[j])
            reason = "MAX_HOLD"
        else:
            out.append(_row(xid, res["status"], O, H, L, i, reason=res["reason"]))
            continue
        net = cash / (entry * (1 + costs.fee)) * 100 - 2 * costs.slip_ticks * tick / entry * 100
        out.append(_row(xid, "OK", O, H, L, i, j, net, reason))
    return out


def simulate_all(O, H, L, C, i, costs: Costs, tick: float) -> list[dict]:
    """tick：進場價附近的升降單位（與陣列同口徑），保守情境滑價用。"""
    O, H, L, C = (np.asarray(x, float) for x in (O, H, L, C))
    entry = O[i + 1]
    out = []
    ema = {n: _ema(C, n) for n in (5, 10, 20)}

    def add(xid, **kw):
        j, px, why = _run(O, H, L, C, i, **kw)
        out.append(_row(xid, "OK", O, H, L, i, j, net_pct(entry, [(1.0, px)], costs, tick), why))

    for n in (1, 3, 5, 10, 20):
        add(f"H{n}", hold=n)
    for n in (5, 10, 20):
        add(f"EMA{n}X", trail=ema[n])
    for s in (5, 7, 10):
        for t in (10, 15, 20, "NONE"):
            add(f"SL{s}_TP{t}", stop=entry * (1 - s / 100), target=None if t == "NONE" else entry * (1 + t / 100))
    add("TS3_EMA5X", trail=ema[5], ts3=True)
    add("TS3_EMA10X", trail=ema[10], ts3=True)
    add("TS3_SL7_TP15", stop=entry * 0.93, target=entry * 1.15, ts3=True)

    stop, A = structural_stop(O, H, L, C, i) if i >= 30 else (None, math.nan)
    if stop is None:
        out += [_row(x, "INVALID_STRUCTURE", O, H, L, i) for x in _E + _STRUCT]
        return out
    out += _e_series(O, H, L, C, i, costs, tick, stop, A)
    r = entry - stop
    for m in (1.5, 2, 3):
        add(f"RT{m:g}", stop=stop, target=entry + m * r)
    dates = [f"{k:06d}" for k in range(len(O))]
    asof = [Bar(dates[k], O[k], H[k], L[k], C[k]) for k in range(max(0, i - 60), i + 1)]
    try:
        t1, _, _ = confirmed_wave_targets(asof, entry)
    except ValueError:
        t1 = None
    if t1 is None:
        out.append(_row("PWH", "NO_TARGET", O, H, L, i))
    else:
        add("PWH", stop=stop, target=t1)
    return out


# ---- 第二輪：波段出場與限價進場（規格 2026-12-02-mainline-round2-swing-design §5–§6） ----
SWING_IDS = ["H20", "H30", "H40", "EMA20X", "TRAIL10", "TRAIL15", "SL10_TP20", "SL10_TPNONE", "SL10_TP30",
             "HALF20_EMA20", "ATR_TRAIL"]
MAX_HOLD_R2 = 60


def entry_price(O, H, L, C, i, mode: str):
    """mode：OPEN（T+1 開盤）或 LIMIT_TC（以 T 收盤價掛限價）。回傳 (status, price)。"""
    if i + 1 >= len(O) or not np.isfinite(O[i + 1]) or not np.isfinite(C[i]):
        return "NO_TRADE", None
    if O[i + 1] / C[i] - 1 >= LIMIT:
        return "LIMIT_UP_OPEN", None
    if mode == "OPEN" or O[i + 1] <= C[i]:
        return "OK", float(O[i + 1])
    if L[i + 1] <= C[i]:
        return "OK", float(C[i])
    return "NO_FILL", None


def simulate_swing(O, H, L, C, i, costs: Costs, tick: float, entry: float, max_hold: int = MAX_HOLD_R2) -> list[dict]:
    O, H, L, C = (np.asarray(x, float) for x in (O, H, L, C))
    k1_open = bool(np.isclose(entry, O[i + 1]))
    ema20 = _ema(C, 20)
    tr = [max(H[j] - L[j], abs(H[j] - C[j - 1]), abs(L[j] - C[j - 1])) for j in range(i - 13, i + 1)]
    A = float(np.nanmean(tr))
    base = dict(entry=entry, max_hold=max_hold, k1_open=k1_open)
    specs = {"H20": dict(hold=20), "H30": dict(hold=30), "H40": dict(hold=40), "EMA20X": dict(trail=ema20),
             "TRAIL10": dict(trail_frac=0.10), "TRAIL15": dict(trail_frac=0.15),
             "SL10_TP20": dict(stop=entry * 0.9, target=entry * 1.2), "SL10_TPNONE": dict(stop=entry * 0.9),
             "SL10_TP30": dict(stop=entry * 0.9, target=entry * 1.3),
             "HALF20_EMA20": dict(stop=entry * 0.9, half_target=entry * 1.2, trail=ema20),
             "ATR_TRAIL": dict(stop=entry - 2 * A, atr_trail=3 * A) if A > 0 else None}
    out = []
    for xid in SWING_IDS:
        sp = specs[xid]
        if sp is None:
            out.append(_row(xid, "INVALID_ATR", O, H, L, i, entry=entry))
            continue
        j, sells, why = _path(O, H, L, C, i, **base, **sp)
        out.append(_row(xid, "OK", O, H, L, i, j, net_pct(entry, sells, costs, tick), why, entry=entry))
    return out
