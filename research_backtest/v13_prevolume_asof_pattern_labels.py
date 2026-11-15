"""V1.3 strictly as-of-T-1 pre-volume research pattern labels (pure/offline).

No provider, network, broker or production scanner integration. This PREV-V13
definition deliberately preserves the frozen 2025 first-year research FVG
clock (T-2 low vs T-4 high); it must NOT overwrite the old fixture-only lab
or be silently conflated with a same-T candle/formation or all-time high.
A 52-week source high is *not* a listing-lifetime all-time high.
"""
from __future__ import annotations
from typing import Mapping, Sequence
import math

V13_PRE_PATTERN_IDS = (
    "pre_low_base_120", "pre_spring_reclaim", "pre_bullish_fvg",
    "pre_20d_high_breakout", "pre_52wk_high_breakout",
    "pre_breakout_momentum", "pre_support_resistance_flip"
)

def _valid(b: Mapping) -> bool:
    try:
        a=[float(b[k]) for k in ("open","max","min","close",
                                 "Trading_Volume","Trading_money")]
    except (ValueError, TypeError, KeyError, OverflowError):
        return False
    o,h,l,c,v,m=a
    return all(math.isfinite(x) and x>0 for x in a) and h>=max(o,l,c) and l<=min(o,h,c)

def asof_prevolume_patterns(
    bars: Sequence[Mapping], t_index: int,
    calendar_index: Mapping[str,int], *, required_prior_bars: int=500
) -> dict:
    """Return seven independent overlapping hypotheses frozen before T.

    Source daily OHLCV must be complete and chronologically distinct.
    All pattern calculations end T-1; T close/volume and later are not read.
    On incomplete/invalid source return UNKNOWN, not false (no-pattern).
    The user's intended strict first-outside-year phase uses 500 valid
    continuous daily bars; for exploratory shorter warmups, explicitly
    set required_prior_bars>=253 and preserve that parameter in results.
    """
    if not isinstance(t_index,int) or not 0<=t_index<len(bars):
        raise IndexError("T index")
    if required_prior_bars<253:
        raise ValueError("Need >=253 previous bars for 52-week high")
    if t_index<required_prior_bars:
        return {"state":"UNKNOWN_INSUFFICIENT_WARMUP","asof_date":None,
                "labels":{k:None for k in V13_PRE_PATTERN_IDS},
                "all_time_high":None}
    hist=bars[t_index-required_prior_bars:t_index]
    if not all(_valid(r) for r in hist):
        return {"state":"UNKNOWN_INVALID_TMINUS1_BAR","asof_date":None,
                "labels":{k:None for k in V13_PRE_PATTERN_IDS},
                "all_time_high":None}
    if len({r["date"] for r in hist})!=len(hist) or any(
        calendar_index.get(b["date"],-1)!=calendar_index.get(a["date"],-100)+1
        for a,b in zip(hist,hist[1:])
    ):
        return {"state":"UNKNOWN_SESSION_GAP","asof_date":None,
                "labels":{k:None for k in V13_PRE_PATTERN_IDS},
                "all_time_high":None}
    c=[float(x["close"]) for x in hist];h=[float(x["max"]) for x in hist]
    l=[float(x["min"]) for x in hist];o=[float(x["open"]) for x in hist]
    ma20=sum(c[-20:])/20
    ma60=sum(c[-60:])/60
    high120=max(h[-120:]);low120=min(l[-120:])
    support=min(l[-21:-1])
    # T-2 breakout above its previous twenty completed highs (T-22..T-3).
    resistance=max(h[-22:-2])
    ret5=c[-1]/c[-6]-1
    flags={
        "pre_low_base_120": high120>low120 and
            (c[-1]-low120)/(high120-low120)<=.35,
        "pre_spring_reclaim": l[-1]<support and c[-1]>support and c[-1]>o[-1],
        # Frozen 2025 V1.3 prototype's PRE-T FVG timing, preserved explicitly.
        "pre_bullish_fvg": l[-2]>h[-4]*1.0025,
        "pre_20d_high_breakout": c[-1]>max(h[-21:-1]),
        "pre_52wk_high_breakout": c[-1]>max(h[-253:-1]),
        "pre_breakout_momentum": c[-1]>ma20>ma60 and .04<=ret5<=.12,
        "pre_support_resistance_flip":
            c[-2]>resistance and .99*resistance<=l[-1]<=1.01*resistance
            and c[-1]>=resistance,
    }
    return {"state":"VALID_TMINUS1","asof_date":hist[-1]["date"],
            "labels":{k:bool(flags[k]) for k in V13_PRE_PATTERN_IDS},
            "all_time_high":None,
            "warnings":["2026_CURRENT_ISSUER_NOT_HISTORIC_PIT",
                        "UNADJUSTED_PRICE_CORPORATE_ACTIONS_UNVERIFIED",
                        "V13_FVG_TMINUS2_VS_TMINUS4_NOT_T_FVG"]}

def pattern_nonexclusive_classification(labels: Mapping) -> tuple:
    """Boolean labels overlap. Never force a winner through priority ordering."""
    if any(x not in (True,False) for x in (labels.get(k) for k in V13_PRE_PATTERN_IDS)):
        raise ValueError("UNKNOWN pattern cannot be treated as False")
    return tuple(k for k in V13_PRE_PATTERN_IDS if labels[k])
