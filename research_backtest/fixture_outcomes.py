"""Synthetic-only event outcome arithmetic. Not live backtesting or trading advice.

All inputs MUST be tagged SYNTHETIC. Selection uses T close and T-1 volumes.
Forward close-to-close returns are descriptive ex-post labels, NOT executable
T-close fills. A real trading simulator requires next-session fill, slippage,
corporate actions, PIT identity and validated market data.
"""
from __future__ import annotations

import datetime as dt
import math

HORIZONS = (1, 3, 5, 10)


def _validate(bars: list[dict]) -> None:
    previous = None
    for bar in bars:
        if bar.get("stock_id") != "SYNTHETIC":
            raise PermissionError("Only synthetic fixtures permitted")
        date = dt.date.fromisoformat(bar["date"])
        if previous is not None and date <= previous:
            raise ValueError("Dates must be unique and strictly increasing")
        previous = date
        o, h, l, c, v = (float(bar[k]) for k in
                         ("open", "high", "low", "close", "volume_shares"))
        if not all(math.isfinite(x) for x in (o, h, l, c, v)):
            raise ValueError("Nonfinite OHLCV")
        if min(o, h, l, c) <= 0 or v < 0 or h < max(o, c, l) or l > min(o, c, h):
            raise ValueError("Invalid OHLCV")


def fixture_outcomes(bars: list[dict], event_index: int, *,
                     round_trip_cost: float = 0.0038) -> dict:
    """T close event; T+H close returns, with explicit right censoring.

    Baseline is the contemporaneous unconditional T-to-T+H return on the
    SAME synthetic series, not a matched non-event control. Caller must
    create PIT-matched controls separately; no causal uplift is claimed.
    """
    if not 0 <= event_index < len(bars):
        raise IndexError("Invalid event index")
    if not math.isfinite(round_trip_cost) or not 0 <= round_trip_cost < 1:
        raise ValueError("Invalid round-trip cost")
    _validate(bars)
    if event_index < 60:
        raise ValueError("At least 60 prior sessions required")
    t = bars[event_index]
    prev = bars[:event_index]
    volumes = [float(x["volume_shares"]) for x in prev]
    denominators = (volumes[-1], sum(volumes[-5:]) / 5, sum(volumes[-60:]) / 60)
    ratios = tuple(float(t["volume_shares"]) / x if x > 0 else None for x in denominators)
    confirmed = float(t["close"]) > float(t["open"]) and any(
        x is not None and x >= 2 for x in ratios
    )
    outcomes = {}
    for horizon in HORIZONS:
        if event_index + horizon >= len(bars):
            outcomes[str(horizon)] = {"status": "RIGHT_CENSORED", "gross": None, "net": None}
        else:
            gross = float(bars[event_index + horizon]["close"]) / float(t["close"]) - 1
            outcomes[str(horizon)] = {
                "status": "OBSERVED",
                "gross": gross,
                "net": (1 + gross) * (1 - round_trip_cost) - 1,
            }
    return {
        "fixture_only": True, "actionable_signal": False,
        "event_confirmed_at": t["date"], "volume_ratios": ratios,
        "confirmed_event": confirmed, "horizons": outcomes,
        "cost_model": "multiplicative_round_trip", "cost_fraction": round_trip_cost,
        "return_basis": "T_close_to_T_plus_H_close_non_executable",
        "causal_uplift": None, "market_backtest": False,
    }
