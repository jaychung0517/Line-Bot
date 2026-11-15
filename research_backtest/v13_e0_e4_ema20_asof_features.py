"""Pure V1.3 as-of-T stock EMA20 feature and full exit-policy registry.

Owner-private real-price replay inputs are stored separately in Drive and must
not be committed. This module has no requests, secrets, trades or timestamps.
The E3 research policy includes FIRST target 25% sold -> fee/tax-inclusive
breakeven for remaining 75% -> SECOND target 25% -> final 50% EMA5/10.
E3_LEGACY is an ablation only; not one of the five candidate families.
"""
from __future__ import annotations
from typing import Mapping, Sequence
import math

MAIN_EXIT_POLICY_IDS = (
    "E0_EMA5", "E0_EMA10",
    "E1_EMA5", "E1_EMA10",
    "E2_EMA5", "E2_EMA10",
    "E3_EMA5", "E3_EMA10",
    "E4_NONE",
)
E3_NO_BREAKEVEN_ABLATION_IDS = ("E3_LEGACY_EMA5", "E3_LEGACY_EMA10")
STUDY_ALL_IDS = MAIN_EXIT_POLICY_IDS + E3_NO_BREAKEVEN_ABLATION_IDS
DISTANCE_EDGES = (-float("inf"), -5., -2., 0., 2., 5., float("inf"))
DISTANCE_BINS = ("<-5%", "[-5,-2)%", "[-2,0)%", "[0,2)%", "[2,5)%", ">=5%")

def _valid(b: Mapping) -> bool:
    try:
        vals = [float(b[k]) for k in (
            "open", "max", "min", "close", "Trading_Volume", "Trading_money"
        )]
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    o,hi,lo,cl,volume,money=vals
    return all(math.isfinite(x) and x>0 for x in vals) and hi>=max(o,lo,cl) and lo<=min(o,hi,cl)

def _ema(closes: Sequence[float], n: int) -> float | None:
    if len(closes)<n:return None
    e=sum(closes[:n])/n
    a=2./(n+1.)
    for v in closes[n:]:e=a*v+(1.-a)*e
    return e

def distance_bin(pct: float) -> str:
    if not math.isfinite(pct):raise ValueError("Nonfinite EMA distance")
    for k in range(6):
        if DISTANCE_EDGES[k]<=pct<DISTANCE_EDGES[k+1]:
            return DISTANCE_BINS[k]
    raise AssertionError("Bin coverage")

def asof_stock_ema20(
    bars: Sequence[Mapping], t_index: int, calendar_index: Mapping[str,int],
    lookback: int=80, slope_sessions: int=5,
) -> dict:
    """Return T close vs EMA20 distance and EMA20 slope 5 sessions earlier.

    All bars are original (not future adjusted) valid daily OHLCV; each source
    day must match the declared T-as-of daily calendar. No lookahead; callers
    should verify historical trading venue/corporate actions separately.
    Do NOT use UNKNOWN to infer a 'below' or zero-EMA stock.
    """
    if lookback<20+slope_sessions or slope_sessions<1:
        raise ValueError("Need enough completed bars and positive slope lookback")
    if t_index<0 or t_index>=len(bars):
        raise IndexError("As-of T index must exist")
    if t_index<max(64,20+slope_sessions-1):
        return {"state":"EMA20_UNKNOWN_WARMUP","ema20":None,
                "pct":None,"slope5":None,"slope_state":"UNKNOWN"}
    recent=bars[max(0,t_index-lookback+1):t_index+1]
    if not all(_valid(b) for b in recent):
        return {"state":"EMA20_UNKNOWN_BAR","ema20":None,
                "pct":None,"slope5":None,"slope_state":"UNKNOWN"}
    for a,b in zip(recent,recent[1:]):
        if calendar_index.get(b["date"],-1)!=calendar_index.get(a["date"],-100)+1:
            return {"state":"EMA20_UNKNOWN_SESSION_GAP","ema20":None,
                    "pct":None,"slope5":None,"slope_state":"UNKNOWN"}
    before=bars[max(0,t_index-slope_sessions-lookback+1):t_index-slope_sessions+1]
    if not all(_valid(b) for b in before):
        return {"state":"EMA20_UNKNOWN_BAR","ema20":None,
                "pct":None,"slope5":None,"slope_state":"UNKNOWN"}
    if len(before)<20:
        return {"state":"EMA20_UNKNOWN_WARMUP","ema20":None,
                "pct":None,"slope5":None,"slope_state":"UNKNOWN"}
    curr=_ema([float(b["close"]) for b in recent],20)
    prev=_ema([float(b["close"]) for b in before],20)
    if curr is None or prev is None or min(curr,prev)<=0:
        return {"state":"EMA20_UNKNOWN_CALC","ema20":None,
                "pct":None,"slope5":None,"slope_state":"UNKNOWN"}
    pct=(float(bars[t_index]["close"])/curr-1.)*100.
    slope=(curr/prev-1.)*100.
    return {"state":distance_bin(pct), "ema20":round(curr,7),
            "pct":round(pct,7), "slope5":round(slope,7),
            "slope_state":"UP" if slope>0 else ("DOWN" if slope<0 else "FLAT")}

def policy_spec(policy_id: str) -> dict:
    """Immutable research design metadata. Does not simulate orders."""
    if policy_id not in STUDY_ALL_IDS:raise ValueError("Unregistered policy")
    family=policy_id.split("_")[0]
    legacy=policy_id.startswith("E3_LEGACY_")
    if legacy:family="E3_LEGACY"
    ema_n=None if family=="E4" else int(policy_id.rsplit("EMA",1)[1])
    return {
        "id":policy_id,"family":family,"ema_exit_period":ema_n,
        "required_confirmed_prior_highs":(0 if family in ("E0","E4") else
                                          1 if family=="E1" else 2),
        "first_target_sell_original_fraction":.25 if family in ("E3","E3_LEGACY") else 0.,
        "second_target_sell_original_fraction":.25 if family in ("E3","E3_LEGACY") else 0.,
        "breakeven_after_first_target_partial_fill":family=="E3",
        "ema_starts_after":("entry_eod" if family=="E0" else
                            "first_target_eod" if family=="E1" else
                            "second_target_eod" if family in ("E2","E3","E3_LEGACY")
                            else "never"),
        "is_main_study":policy_id in MAIN_EXIT_POLICY_IDS,
    }

EXPLORATORY_ONLY=True
