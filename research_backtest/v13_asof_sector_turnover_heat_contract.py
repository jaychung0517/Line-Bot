"""Pure offline as-of-T-1 industry turnover heat feature.

Exploratory research only. The caller supplies chronologically aligned,
continuously observed, as-of-signal market-session sector-turnover shares.
No provider request, no production scanner, no quotes or order logic.

Careful: an industry label from a 2026 snapshot CANNOT be passed off as
historical issuer-day or theme-membership point-in-time evidence.
"""
from __future__ import annotations
import math
import statistics
from collections.abc import Sequence

WINDOW = 60
MAIN_STATES = ("COLD_LT0P8", "NORMAL", "WARM_1P2", "HOT_1P5")
UNKNOWN = "UNKNOWN_SOURCE_OR_HISTORY"


def _valid_positive(x) -> bool:
    try:
        v = float(x)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(v) and v > 0


def same_venue_sector_share(sector_money, venue_source_pool_money) -> float | None:
    """Sample-universe share, NOT official full market share or cash inflow."""
    if not _valid_positive(venue_source_pool_money):
        return None
    try:
        sector = float(sector_money)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(sector) or not 0 <= sector <= float(venue_source_pool_money):
        return None
    return sector / float(venue_source_pool_money)


def sector_share_excluding_signal_stock(
    sector_money, venue_source_pool_money, stock_money
) -> float | None:
    """Audit only. Excludes T-signal stock from sector *and* venue total."""
    try:
        s, v, x = map(float, (sector_money, venue_source_pool_money, stock_money))
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(z) for z in (s, v, x)):
        return None
    if x < 0 or s < x or v < s or v <= x:
        return None
    return (s-x)/(v-x)


def asof_tminus1_sector_heat(shares: Sequence, t_index: int,
                             *, min_sector_constituents: int = 5,
                             observed_constituents: int = 5,
                             stable_source_coverage: bool = True) -> dict:
    """At event T compare S(T-1) to median S(T-61..T-2).

    The preceding 61 aligned venue sessions, not calendar days, must all
    have valid shares. Any gap/source-coverage failure returns UNKNOWN;
    missing dates are never forward-filled or treated as zero.
    The T-day explosion itself and all T+1 data are never read.
    """
    if not isinstance(t_index, int) or not 0 <= t_index < len(shares):
        raise IndexError("Signal session T index absent")
    base = {"state": UNKNOWN, "prior_share": None, "baseline_median": None,
            "heat_ratio": None, "uses_current_T": False,
            "uses_future_Tplus1": False, "historical_PIT_validated": False}
    if (min_sector_constituents < 5 or
            observed_constituents < min_sector_constituents or
            not stable_source_coverage or t_index < WINDOW + 1):
        return base
    prior = shares[t_index-1]
    window = shares[t_index-WINDOW-1:t_index-1]
    if len(window) != WINDOW or not _valid_positive(prior) or not all(
            _valid_positive(v) for v in window):
        return base
    median = statistics.median(float(v) for v in window)
    ratio = float(prior)/median
    # Stable decimal-like threshold behavior against floating division noise.
    eps = 1e-12
    state = ("HOT_1P5" if ratio + eps >= 1.5 else
             "WARM_1P2" if ratio + eps >= 1.2 else
             "COLD_LT0P8" if ratio < 0.8 - eps else "NORMAL")
    return {**base, "state": state, "prior_share": float(prior),
            "baseline_median": median, "heat_ratio": ratio}


RESEARCH_ONLY = True
