"""Synthetic-only, pre-T matched historical non-event controls.

All controls finish their 10-session outcome window by event T; selection
uses only each candidate's own T/T-1 information and no forward returns.
This is a diagnostic descriptive baseline, NOT causal or executable alpha.
"""
from __future__ import annotations

import math

from research_backtest.fixture_outcomes import HORIZONS, _validate, fixture_outcomes


def _pre_t_features(bars: list[dict], index: int) -> tuple[int, int]:
    """Price location and volume regime from T-1 ONLY."""
    prior = bars[index - 20:index]
    closes = [float(b["close"]) for b in prior]
    volumes = [float(b["volume_shares"]) for b in prior]
    ma20 = sum(closes) / 20
    vol20 = sum(volumes) / 20
    price_bucket = int(math.floor((closes[-1] / ma20 - 1) / 0.05))
    volume_bucket = int(math.floor(volumes[-1] / vol20)) if vol20 > 0 else -1
    return price_bucket, min(volume_bucket, 5)


def synthetic_historical_baseline(
    bars: list[dict], event_index: int, *, round_trip_cost: float = 0.0038,
    max_controls: int = 20,
) -> dict:
    """Find prior completed, pre-T feature-matched non-events, no future leakage.

    Candidate control T+10 must be <= event T, and T must be at least 60.
    Matching uses coarse T-1 price/volume buckets, with no outcome ranking.
    Empty controls yield explicit NO_MATCH; do not fabricate zero uplift.
    """
    _validate(bars)
    if not isinstance(max_controls, int) or isinstance(max_controls, bool) or max_controls < 1:
        raise ValueError("max_controls must be positive integer")
    event = fixture_outcomes(bars, event_index, round_trip_cost=round_trip_cost)
    if not event["confirmed_event"]:
        raise ValueError("Target must be a confirmed synthetic volume event")
    target_features = _pre_t_features(bars, event_index)
    eligible = []
    for i in range(60, event_index - max(HORIZONS) + 1):
        if _pre_t_features(bars, i) != target_features:
            continue
        candidate = fixture_outcomes(bars, i, round_trip_cost=round_trip_cost)
        if not candidate["confirmed_event"]:
            eligible.append((i, candidate))
    # Nearest prior completed controls first; deterministic, never outcome-ranked.
    selected = eligible[-max_controls:][::-1]
    controls = {}
    for h in HORIZONS:
        key = str(h)
        values = [c["horizons"][key]["net"] for _, c in selected]
        if not values or any(v is None for v in values):
            controls[key] = {"status": "NO_MATCH", "count": 0, "mean_net": None,
                             "event_minus_control_net": None}
        else:
            event_net = event["horizons"][key]["net"]
            controls[key] = {
                "status": "OBSERVED" if event_net is not None else "EVENT_RIGHT_CENSORED",
                "count": len(values), "mean_net": sum(values) / len(values),
                "event_minus_control_net": (event_net - sum(values) / len(values))
                if event_net is not None else None,
            }
    return {
        "synthetic_only": True, "market_backtest": False, "causal_uplift": None,
        "actionable_signal": False, "selection_basis": "pre_T_20bar_price_volume_buckets",
        "control_window": "completed_by_event_T", "event_index": event_index,
        "control_indices": [i for i, _ in selected], "event": event,
        "non_event_baseline": controls,
    }
