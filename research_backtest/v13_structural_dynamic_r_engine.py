"""V1.3 formal candidate structural-risk, day3 conditional exit, EOD trailing.

Pure OFFLINE OHLC model. No provider calls, no orders, no fixed % stop.
Only the next completed bar can react to prior-day close-confirmed stop changes.
Historic issuer/rights and actual limit-order fill gates remain blocked.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import math

@dataclass(frozen=True)
class Entry:
    signal_close: float
    signal_high: float
    prior_completed_k_low: float  # For T+1 entry this is the completed T low.
    pattern_structural_stop: float
    atr14_prior: float
    breakout_pattern: bool=False
    max_structural_distance_atr: Optional[float]=None
    limit_premium: float=0.01  # Entry execution price control, NOT stop.
    breakaway_gap_skip: float=0.03

@dataclass(frozen=True)
class Bar:
    date:str
    open:float
    high:float
    low:float
    close:float
    ema10:Optional[float]=None
    ema20:Optional[float]=None
    confirmed_swing_low:Optional[float]=None
    unverified_corporate_action:bool=False
    halted_or_untradable:bool=False

@dataclass(frozen=True)
class Policy:
    progress_check_holding_day:int=3
    # T0 / T1 / T2 alternatives in original V1.2; EOD day3 conditional only.
    minimum_progress_R:float=0.0
    use_breakout_previous_bar_low:bool=True
    trail_with_ema10:bool=False
    trail_with_ema20:bool=False
    trail_with_confirmed_swing:bool=False
    break_even_after_1R:bool=False
    round_trip_cost_fraction:float=0.0038

@dataclass
class Result:
    status:str
    entry:Optional[float]
    initial_stop:Optional[float]
    stop_anchor:str
    initial_R0:Optional[float]
    exit_date:Optional[str]
    exit_price:Optional[float]
    exit_reason:str
    net_R:Optional[float]
    held_days:int
    eod_stop_records:list


def validate_bar(bar:Bar)->None:
    vals=[bar.open,bar.high,bar.low,bar.close]
    if (any(not math.isfinite(x) for x in vals) or min(vals)<=0 or
        bar.high<max(bar.open,bar.low,bar.close) or
        bar.low>min(bar.open,bar.high,bar.close)):
        raise ValueError("Invalid usable non-emerging original OHLC")


def ema(values:list[float],period:int)->float:
    """Common seeded EMA using first-period SMA only as an initialization.

    Use only prices already observed; includes no T+1 future price at T.
    """
    if period<2 or len(values)<period or any(
        not math.isfinite(x) or x<=0 for x in values
    ):
        raise ValueError("EMA insufficient valid prior source bars")
    level=sum(values[:period])/period
    alpha=2/(period+1)
    for x in values[period:]:
        level=alpha*x+(1-alpha)*level
    return level


def choose_anchor(entry_price:float,spec:Entry)->tuple[float,str]:
    if (not math.isfinite(entry_price) or entry_price<=0 or
        min(spec.signal_close,spec.prior_completed_k_low,
            spec.pattern_structural_stop,spec.atr14_prior)<=0):
        raise ValueError("Cannot price initial structural stop")
    old=spec.pattern_structural_stop
    if old>=entry_price:
        raise ValueError("Pattern structural stop must be below executable entry")
    if spec.breakout_pattern and spec.max_structural_distance_atr is not None:
        limit=spec.max_structural_distance_atr
        if not math.isfinite(limit) or limit<=0:
            raise ValueError("Invalid ATR-distance threshold")
        if (entry_price-old)/spec.atr14_prior>limit:
            recent=spec.prior_completed_k_low
            if not 0<recent<entry_price:
                raise ValueError("Last completed K low invalid; cannot fabricate % stop")
            return recent,"PREVIOUS_COMPLETED_K_LOW_AFTER_FAR_STRUCTURE"
    return old,"ASOF_PATTERN_STRUCTURAL_ANCHOR"


def net_r(entry_price:float,exit_price:float,risk:float,cost_fraction:float)->float:
    if (min(entry_price,exit_price,risk)<=0 or not 0<=cost_fraction<0.1):
        raise ValueError("Invalid entry/risk/cost")
    return ((exit_price/entry_price-1)-cost_fraction)/(risk/entry_price)


def simulate(spec:Entry,bars:list[Bar],policy:Policy=Policy())->Result:
    """Stop priority > due time-exit > EOD next-day trail.

    Day K intraday ambiguous when multiple exits are possible: this engine
    only has stop triggers, not same-day take-profit targets; conservative
    OHLC assumes stop touched => exit at stop (open if gapped below).
    Company actions or venue halts censor rather than invent an exit.
    """
    if not bars:
        return Result("RIGHT_CENSORED_NO_TPLUS1",None,None,"",None,None,None,
                      "NO_SOURCE_BAR",None,0,[])
    if (policy.progress_check_holding_day<2 or
        not math.isfinite(policy.minimum_progress_R) or
        not 0<=policy.round_trip_cost_fraction<.1):
        raise ValueError("Invalid dynamic exit policy")
    for left,right in zip(bars,bars[1:]):
        if left.date>=right.date:
            raise ValueError("Source daily dates out of order")
    first=bars[0]
    if first.halted_or_untradable or first.unverified_corporate_action:
        return Result("UNCERTAIN_NO_ENTRY",None,None,"",None,None,None,
                      "UNTRADEABLE_OR_ACTION_ON_ENTRY",None,0,[])
    validate_bar(first)
    if first.open>spec.signal_close*(1+spec.breakaway_gap_skip):
        return Result("NOT_FILLED",None,None,"",None,None,None,
                      "GAP_ABOVE_ENTRY_SKIP",None,0,[])
    if first.open>spec.signal_close*(1+spec.limit_premium):
        return Result("NOT_FILLED",None,None,"",None,None,None,
                      "ABOVE_LIMIT_ENTRY_NOT_GUARANTEED",None,0,[])
    entry=first.open
    initial_stop,anchor=choose_anchor(entry,spec)
    risk=entry-initial_stop
    effective_stop=initial_stop
    pending_time_exit=False
    stop_history=[]
    for held,day in enumerate(bars,1):
        if day.halted_or_untradable or day.unverified_corporate_action:
            return Result("RIGHT_CENSORED_SOURCE_OR_ACTION",entry,initial_stop,anchor,
                 risk,None,None,"HALT_OR_CORPORATE_ACTION_LEDGER_UNVERIFIED",None,
                 held-1,stop_history)
        validate_bar(day)
        # Compare stop at OPEN before using today's high/low; realistic gap risk.
        if day.open<=effective_stop:
            return Result("SIMULATED_EXIT",entry,initial_stop,anchor,risk,day.date,
                          day.open,"GAP_THROUGH_EFFECTIVE_STOP",
                          net_r(entry,day.open,risk,policy.round_trip_cost_fraction),
                          held,stop_history)
        if pending_time_exit:
            # Day-3 close time-exit executes next day at the OPEN; day-4
            # intraday low cannot precede this exit.
            return Result("SIMULATED_EXIT",entry,initial_stop,anchor,risk,day.date,
                          day.open,"CONDITIONAL_TIME_EXIT_NEXT_OPEN",
                          net_r(entry,day.open,risk,policy.round_trip_cost_fraction),
                          held,stop_history)
        if day.low<=effective_stop:
            return Result("SIMULATED_EXIT",entry,initial_stop,anchor,risk,day.date,
                          effective_stop,"INTRADAY_EFFECTIVE_STOP",
                          net_r(entry,effective_stop,risk,policy.round_trip_cost_fraction),
                          held,stop_history)
        # EOD-only confirmation; new candidate is effective NEXT session only.
        stop_for_next=effective_stop
        if day.close>spec.signal_high:
            if policy.use_breakout_previous_bar_low:
                stop_for_next=max(stop_for_next,day.low)
            if policy.trail_with_ema10 and day.ema10 is not None:
                stop_for_next=max(stop_for_next,day.ema10)
            if policy.trail_with_ema20 and day.ema20 is not None:
                stop_for_next=max(stop_for_next,day.ema20)
            if (policy.trail_with_confirmed_swing and
                day.confirmed_swing_low is not None):
                stop_for_next=max(stop_for_next,day.confirmed_swing_low)
        progress=net_r(entry,day.close,risk,policy.round_trip_cost_fraction)
        if policy.break_even_after_1R and progress>=1:
            # Model break-even in prices; actual fee-inclusive offset is
            # separately required by the V1.2 production-grade ledger.
            stop_for_next=max(stop_for_next,entry)
        if stop_for_next>=day.close:
            # Closing below new defense cannot trigger retrospective fill;
            # limit tomorrow's defense to prior valid known stop and mark.
            stop_for_next=effective_stop
        stop_history.append({"date":day.date,"held_day":held,
                             "effective_stop_today":effective_stop,
                             "stop_next_day":stop_for_next,
                             "EOD_progress_net_R":round(progress,6)})
        effective_stop=stop_for_next
        if (held==policy.progress_check_holding_day and
            progress<=policy.minimum_progress_R):
            pending_time_exit=True
    return Result("RIGHT_CENSORED_MORE_SOURCE_REQUIRED",entry,initial_stop,
                  anchor,risk,None,None,"NEEDS_NEXT_AVAILABLE_TRADING_DAY",None,
                  len(bars),stop_history)


FORMAL_INVESTABLE_GATE="NOT_YET_PIT_CORPORATE_FILLS_VERIFIED"
