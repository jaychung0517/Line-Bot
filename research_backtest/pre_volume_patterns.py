"""Fixture-only definitions of pre-volume T-1 price patterns.

NOT an operational signal, full-history high, actionable research, or PnL.
Market data are intentionally rejected until historical identity/calendar/action/PIT
and licensing/cross-vendor gates can be verified independently.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Sequence

from research_backtest.history_quality import baseline

PATTERN_NAMES = (
    "low_base", "spring_reclaim", "bullish_fvg", "prior_20d_breakout",
    "prior_52w_breakout", "breakout_momentum", "support_resistance_flip",
)


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def label_fixture_event(bars: list[dict], event_index: int, min_history: int = 500) -> dict | None:
    """Classify *synthetic fixtures only*; T confirms volume/red candle.

    All pattern prices end at T-1. An event has the same T-1 prior-only
    V1/V5/V60 >= 2 condition as Phase 1, plus a red T daily candle.
    Returns None if insufficient data or there is no confirmed event.
    """
    if not 0 <= event_index < len(bars):
        raise IndexError("event_index outside bars")
    if min_history < 500:
        raise ValueError("fixture lab requires >= 500 prior bars")
    if event_index < min_history:
        return None
    used = bars[:event_index + 1]  # Never inspect T+1 or any later bar.
    if any(row.get("stock_id") != "SYNTHETIC" for row in used):
        raise PermissionError("Fixture lab rejects provider/market data until QA gates pass")
    for row in used:
        try:
            dt.date.fromisoformat(row["date"])
            o, h, l, c, v = (float(row[k]) for k in ("open", "high", "low", "close", "volume_shares"))
            if not all(map(math.isfinite, (o, h, l, c, v))) or min(o, h, l, c) <= 0 or v < 0 or h < max(o, c, l) or l > min(o, c, h):
                raise ValueError("Invalid synthetic OHLCV")
        except (KeyError, TypeError, OverflowError) as exc:
            raise ValueError("Invalid fixture row") from exc
    event = baseline(used, event_index, min_history=min_history)
    if event is None or not event["base_volume_event"]:
        return None
    prior = used[:-1]  # T-1 is the final permitted price for patterns.
    prev, breakout_candle = prior[-1], prior[-2]
    prev20 = prior[-21:-1]
    prev60 = prior[-60:]
    prev120 = prior[-120:]
    prev252 = prior[-253:-1]
    lo120, hi120 = min(b["low"] for b in prev120), max(b["high"] for b in prev120)
    lo20, hi20 = min(b["low"] for b in prior[-20:]), max(b["high"] for b in prior[-20:])
    support = min(b["low"] for b in prev20)
    resistance = max(b["high"] for b in prior[-22:-2])
    ma20 = _mean([b["close"] for b in prior[-20:]])
    ma60 = _mean([b["close"] for b in prev60])
    momentum5 = prev["close"] / prior[-6]["close"] - 1
    gap = prior[-1]["low"] / prior[-3]["high"] - 1

    labels = {
        "low_base": (hi20 / lo20 - 1 <= .12 and
                     (prev["close"] - lo120) / (hi120 - lo120) <= .35 and
                     prev["close"] <= ma60 * 1.05) if hi120 > lo120 else False,
        "spring_reclaim": (prev["low"] < support and prev["close"] > support and
                           prev["close"] > prev["open"]),
        "bullish_fvg": gap >= .0025,
        "prior_20d_breakout": prev["close"] > max(b["high"] for b in prev20),
        "prior_52w_breakout": prev["close"] > max(b["high"] for b in prev252),
        "breakout_momentum": (prev["close"] > ma20 > ma60 and .04 <= momentum5 <= .12),
        "support_resistance_flip": (breakout_candle["close"] > resistance and
                                    .99 * resistance <= prev["low"] <= 1.01 * resistance and
                                    prev["close"] >= resistance),
    }
    return {"event_date": event["confirmed_at"], "features_asof": event["features_asof"],
            "fixture_only": True, "unadjusted_prices": True,
            "actionable_signal": False, "returns_or_pnl": None,
            "all_time_high": None,  # A 252-session break is never called an ATH.
            "volume_ratios": dict(zip(("V1", "V5", "V60"), event["ratios"])),
            "labels": labels}
