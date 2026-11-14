"""V1.3 first-year research CONTRACT, not a production screener/backtester.

Executable full offline reconstruction and private 44,883-event audit:
owner-only Drive ZIP recorded in V13_YEAR1_FIRST_EXPLORATORY_FINDINGS.md.

Keep original price bars for signal formation. Historic ordinary issuer-day,
corporate entitlements, venue-session definitions and fill certainty remain
unverified, so this module does not claim investment-grade realized PnL.
"""
from __future__ import annotations
import math

PERIOD = ("2025-11-13", "2026-11-13")
SOURCE_WARMUP_BEGIN = "2023-01-01"
REFERENCE_CURRENT_VENUE_ASOF = "2026-11-13"
MIN_SOURCE_BACK_BARS = 60
DEFAULT_VOLUME_MULTIPLIER = 2.0
ROUND_TRIP_COST_SCENARIO = 0.0038
FIXED_R0_SCENARIO = 0.03
ENTRY_MAX_OVER_T_CLOSE = 1.01
VOLUME_BINS = (
    (2.0, 2.5, "2.0-2.5x"),
    (2.5, 3.0, "2.5-3.0x"),
    (3.0, 4.0, "3.0-4.0x"),
    (4.0, 6.0, "4.0-6.0x"),
    (6.0, float("inf"), "6.0x_plus"),
)
SOURCE_PRET_PATTERN_REGISTRY = (
    "low_base_120", "20d_high_breakout", "52week_high_breakout",
    "spring_reclaim", "bullish_FVG", "inside_day", "three_higher_lows",
    "pullback_MA10", "MA20_above_MA60", "close_above_MA20",
    "volume_contraction_5v20", "tight_range_5v20",
    "momentum_5d_5pct", "RSI14_55to75", "near_20d_low",
    "prior_bullish_K", "prior_5day_negative", "prior_breakout_5day",
    "expanding_range_5v20", "reversal_hammer",
)
FIRST_SOURCE_YEAR1_SIGNALS = 44883
FIRST_SOURCE_CURRENT_ASOF_COMPANIES = 1990
FIRST_SOURCE_DISTINCT_SIGNAL_CODES = 1906
FIRST_SOURCE_SIMULATED_FILLED = 31037
MAIN_BACKTEST_GATE = "EXPLORATORY_ONLY_NO_PIT_CORPORATE_EXECUTION_VALIDATION"


def volume_multipliers(t_volume: float, last_volume: float,
                       prior_five_ma: float, prior_sixty_ma: float) -> tuple:
    """ALL denominators are strictly before T; no intraday projected volume."""
    vals=(t_volume,last_volume,prior_five_ma,prior_sixty_ma)
    if any(not math.isfinite(x) or x <= 0 for x in vals):
        raise ValueError("No valid strictly prior positive source shares")
    return (t_volume/last_volume,t_volume/prior_five_ma,
            t_volume/prior_sixty_ma)


def source_volume_confirmation(ratios: tuple[float,...], threshold=2.0) -> bool:
    if len(ratios)!=3 or not math.isfinite(threshold) or threshold<=1:
        raise ValueError("Invalid period or ratio")
    if any(not math.isfinite(r) or r<=0 for r in ratios):
        raise ValueError("Invalid daily source ratio")
    return max(ratios)>=threshold


def volume_bin(ratio: float) -> str:
    if not math.isfinite(ratio) or ratio<2:
        raise ValueError("Bin only an already 2x-confirmed source event")
    for left,right,name in VOLUME_BINS:
        if left<=ratio<right:
            return name
    raise RuntimeError("Missing closed volume range")


def hypothetical_net_R(entry: float, exit_price: float,
                       cost_fraction=ROUND_TRIP_COST_SCENARIO,
                       initial_risk=FIXED_R0_SCENARIO) -> float:
    """Scenario return only; dividends/cash-stock actions NOT reconciled."""
    if (min(entry,exit_price,initial_risk)<=0 or
            any(not math.isfinite(x) for x in
                (entry,exit_price,cost_fraction,initial_risk)) or
            cost_fraction<0 or cost_fraction>=0.1):
        raise ValueError("Invalid price, fee or risk")
    return (exit_price/entry-1-cost_fraction)/initial_risk


def initial_stop_gap_exit(entry:float,session_open:float,session_low:float,
                          risk=FIXED_R0_SCENARIO)->float | None:
    """STOP-3pct *diagnostic*: overnight gap uses worse actual open."""
    if min(entry,session_open,session_low)<=0 or risk<=0 or risk>=1:
        raise ValueError("Invalid source prices")
    stop=entry*(1-risk)
    if session_open<=stop:
        return session_open
    if session_low<=stop:
        return stop
    return None


def result_quality_gate()->dict:
    return {
        "all_2026_current_official_four_digit_company_sources_checked":True,
        "complete_historic_issuer_pit_and_delisted_universe":False,
        "source_calendar_independent_official_verified":False,
        "all_corporate_action_entitlements_verified":False,
        "tpex_full_volume_source_contract_verified":False,
        "actual_order_fills_or_5stock_portfolio_verified":False,
        "full_V12_dynamic_exit_simulator_computed":False,
        "formal_investable_claim_allowed":False,
        "gate":MAIN_BACKTEST_GATE,
    }
