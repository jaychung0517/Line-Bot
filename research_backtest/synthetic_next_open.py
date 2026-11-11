"""Synthetic-only conservative next-session opening-fill diagnostic.

This is not a market backtest: no spread, queue, auction allocation,
corporate-action adjustment, executable fills or market eligibility is proven.
"""
from __future__ import annotations

import math

from research_backtest.fixture_outcomes import HORIZONS, _validate, fixture_outcomes


def synthetic_next_open_outcomes(
    bars: list[dict], event_index: int, *,
    max_entry_premium: float = 0.01,
    skip_gap_above: float = 0.03,
    round_trip_cost: float = 0.0038,
) -> dict:
    """Conservatively model a hypothetical T+1 open entry, never T close.

    When the open exceeds the limit, an intraday limit fill cannot be
    established from OHLC and is never fabricated. T+H close is a descriptive
    horizon exit, not a guaranteed execution price. An event without T+1
    is explicitly right-censored.
    """
    _validate(bars)
    if not isinstance(event_index, int) or isinstance(event_index, bool):
        raise ValueError("event_index must be an integer")
    if not all(math.isfinite(x) for x in
               (max_entry_premium, skip_gap_above, round_trip_cost)):
        raise ValueError("nonfinite execution parameter")
    if not (0 <= max_entry_premium < skip_gap_above < 1):
        raise ValueError("invalid premium/gap constraints")
    if not 0 <= round_trip_cost < 1:
        raise ValueError("invalid cost")
    event = fixture_outcomes(bars, event_index, round_trip_cost=round_trip_cost)
    if not event["confirmed_event"]:
        raise ValueError("T must be a confirmed synthetic red-candle volume event")
    result = {
        "synthetic_only": True, "market_backtest": False,
        "executable_fill_verified": False, "corporate_actions_verified": False,
        "actionable_signal": False, "entry_basis": "hypothetical_T_plus_1_open",
        "exit_basis": "T_plus_H_close_descriptive_only",
        "event_index": event_index, "horizons": {},
    }
    if event_index + 1 >= len(bars):
        result["entry_status"] = "RIGHT_CENSORED"
        result["horizons"] = {str(h): {"status": "RIGHT_CENSORED", "gross": None, "net": None}
                              for h in HORIZONS}
        return result
    close_t = float(bars[event_index]["close"])
    open_next = float(bars[event_index + 1]["open"])
    gap = open_next / close_t - 1
    result["opening_gap"] = gap
    if gap > skip_gap_above:
        status = "SKIP_GAP"
    elif open_next > close_t * (1 + max_entry_premium):
        status = "NO_FILL_UNCERTAIN"
    else:
        status = "HYPOTHETICAL_OPEN_FILL"
    result["entry_status"] = status
    result["hypothetical_entry_price"] = open_next if status == "HYPOTHETICAL_OPEN_FILL" else None
    for h in HORIZONS:
        if status != "HYPOTHETICAL_OPEN_FILL":
            result["horizons"][str(h)] = {"status": status, "gross": None, "net": None}
        elif event_index + h >= len(bars):
            result["horizons"][str(h)] = {"status": "RIGHT_CENSORED", "gross": None, "net": None}
        else:
            gross = float(bars[event_index + h]["close"]) / open_next - 1
            result["horizons"][str(h)] = {
                "status": "HYPOTHETICAL_NOT_EXECUTABLE", "gross": gross,
                "net": (1 + gross) * (1 - round_trip_cost) - 1,
            }
    return result
