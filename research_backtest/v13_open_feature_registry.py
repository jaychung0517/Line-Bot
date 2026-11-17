"""Extensible V1.3 research-only pre-signal and market feature catalog.

Stock: strictly T-1 and older.  Market: finalized T close for T+1 decisions.
This is a feature ENGINE, not an alpha model, execution engine, sector PIT
certificate, or official TAIEX source acceptance gate. No I/O or provider calls.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt
from typing import Mapping, Sequence


@dataclass(frozen=True)
class FeatureSpec:
    feature_id: str
    family: str
    asof: str
    min_bars: int
    needs_market_history: bool = False


STOCK_NEW = (
    FeatureSpec("pre_nr4", "range", "T-1", 7),
    FeatureSpec("pre_nr7", "range", "T-1", 7),
    FeatureSpec("pre_vcp_proxy_20x3", "price_volume", "T-1", 60),
    FeatureSpec("pre_bb20_width_bottom20pct_120", "volatility", "T-1", 120),
    FeatureSpec("pre_false_breakdown_reclaim40", "structure", "T-1", 41),
    FeatureSpec("pre_dry_volume_3v20", "volume", "T-1", 20),
    FeatureSpec("pre_ema10_up_5", "trend", "T-1", 120),
    FeatureSpec("pre_ema_stack_5_10_20", "trend", "T-1", 120),
    FeatureSpec("pre_relative_strength20_gt_taiex", "relative_strength", "T-1", 21, True),
)
MARKET_NEW = (
    FeatureSpec("market_ema5_up_5", "market_slope", "T_close", 60),
    FeatureSpec("market_ema10_up_5", "market_slope", "T_close", 60),
    FeatureSpec("market_ema20_up_5", "market_slope", "T_close", 60),
    FeatureSpec("market_ema5_gt_ema10_gt_ema20", "market_stack", "T_close", 60),
    FeatureSpec("market_price_gt_ema20_by1pct", "market_distance", "T_close", 60),
    FeatureSpec("market_price_lt_ema20_by1pct", "market_distance", "T_close", 60),
    FeatureSpec("market_gt_ema5_and_ema5_up", "market_joint", "T_close", 60),
)
BASE_REGISTRY = {spec.feature_id: spec for spec in STOCK_NEW + MARKET_NEW}
FEATURE_SET_VERSION = "V13_OPEN_CANDIDATE_20261117"


def expand_registry(existing: Mapping[str, FeatureSpec],
                    proposed: Sequence[FeatureSpec]) -> dict[str, FeatureSpec]:
    """Extend without rewriting or reordering prior frozen feature definitions."""
    result = dict(existing)
    for spec in proposed:
        if not isinstance(spec, FeatureSpec) or not spec.feature_id:
            raise ValueError("FeatureSpec required")
        if spec.feature_id in result:
            raise ValueError("Duplicate/frozen feature ID: " + spec.feature_id)
        if spec.asof not in ("T-1", "T_close") or spec.min_bars < 1:
            raise ValueError("Invalid timing or history requirement")
        if spec.asof == "T-1" and not spec.feature_id.startswith("pre_"):
            raise ValueError("Prior-stock feature must have pre_ prefix")
        if spec.asof == "T_close" and not spec.feature_id.startswith("market_"):
            raise ValueError("Market feature must have market_ prefix")
        result[spec.feature_id] = spec
    return result


def _real(value: object) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Non-numeric input") from exc
    if not isfinite(x):
        raise ValueError("Non-finite input")
    return x


def _ema(prices: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(prices)
    if len(prices) < period:
        return out
    v = sum(prices[:period]) / period
    out[period - 1] = v
    for i in range(period, len(prices)):
        v = 2.0 / (period + 1) * prices[i] + (1.0 - 2.0 / (period + 1)) * v
        out[i] = v
    return out


def _stock_valid(bar: Mapping) -> bool:
    try:
        op, hi, lo, cl = (_real(bar[k]) for k in ("open", "max", "min", "close"))
        vol = _real(bar["Trading_Volume"])
        money = _real(bar["Trading_money"])
        return min(op, hi, lo, cl, vol, money) > 0 and hi >= max(op, cl, lo) and lo <= min(op, cl)
    except (ValueError, KeyError):
        return False


def _unknown_stock(reason: str) -> dict:
    return {"state": reason, "version": FEATURE_SET_VERSION,
            "asof_date": None, "labels": {name: None for name in BASE_REGISTRY
            if name.startswith("pre_")}, "formal_research_accepted": False}


def stock_features_pre_t(bars: Sequence[Mapping], t_index: int,
                         calendar_index: Mapping[str, int], *,
                         required_prior_bars: int = 120,
                         taiex_price_tminus1: Mapping[str, float] | None = None) -> dict:
    """All signal-stock features see T-1 and earlier, never T OHLCV.

    required_prior_bars>=120; caller must supply independent session sequence.
    A T-1 / T calendar gap is UNKNOWN, never an absence of a pattern.
    Optional relative strength requires the same exact 21 dated T-1 index bars;
    missing benchmark => None, not false. It stays exploratory until accepted
    by the independent full-history official spot-price gate.
    """
    if not isinstance(t_index, int) or t_index < 0 or t_index >= len(bars):
        raise IndexError("Invalid T index")
    if required_prior_bars < 120:
        raise ValueError("120 completed stock bars minimum")
    if t_index < required_prior_bars:
        return _unknown_stock("UNKNOWN_INSUFFICIENT_WARMUP")
    hist = list(bars[t_index - required_prior_bars:t_index])
    if not all(_stock_valid(b) for b in hist):
        return _unknown_stock("UNKNOWN_INVALID_HISTORIC_OHLCV")
    dates = [b.get("date") for b in hist]
    t_day = bars[t_index].get("date")
    if (not all(isinstance(d, str) for d in dates) or
            not isinstance(t_day, str) or len(set(dates)) != len(dates) or
            any(calendar_index.get(b, -1) != calendar_index.get(a, -999) + 1
                for a, b in zip(dates, dates[1:] + [t_day]))):
        return _unknown_stock("UNKNOWN_STOCK_SESSION_ALIGNMENT")
    c = [_real(b["close"]) for b in hist]
    h = [_real(b["max"]) for b in hist]
    l = [_real(b["min"]) for b in hist]
    op = [_real(b["open"]) for b in hist]
    v = [_real(b["Trading_Volume"]) for b in hist]
    ranges = [hi - lo for hi, lo in zip(h, l)]
    ema5, ema10, ema20 = (_ema(c, n) for n in (5, 10, 20))
    width = []
    for end in range(20, len(c) + 1):
        w = c[end - 20:end]
        mean = sum(w) / 20
        dev = sqrt(sum((x - mean) ** 2 for x in w) / 20)
        width.append(4 * dev / mean)
    threshold = sorted(width)[int((len(width) - 1) * .2)]
    widths = []
    volumes = []
    for a, b in ((-60, -40), (-40, -20), (-20, None)):
        highs = h[a:b]
        lows = l[a:b]
        vols = v[a:b]
        widths.append((max(highs) - min(lows)) / max(highs))
        volumes.append(sum(vols) / len(vols))
    prev40_low = min(l[-41:-1])
    labels = {
        "pre_nr4": ranges[-1] < min(ranges[-4:-1]),
        "pre_nr7": ranges[-1] < min(ranges[-7:-1]),
        "pre_vcp_proxy_20x3": (
            widths[0] > widths[1] > widths[2] and
            volumes[0] > volumes[1] > volumes[2] and
            c[-1] > ema20[-1]
        ),
        "pre_bb20_width_bottom20pct_120": width[-1] <= threshold,
        "pre_false_breakdown_reclaim40": l[-1] < prev40_low < c[-1],
        "pre_dry_volume_3v20": sum(v[-3:]) / 3 < .55 * sum(v[-20:]) / 20,
        "pre_ema10_up_5": ema10[-1] > ema10[-6],
        "pre_ema_stack_5_10_20": ema5[-1] > ema10[-1] > ema20[-1],
        "pre_relative_strength20_gt_taiex": None,
    }
    if taiex_price_tminus1 is not None:
        # T-1 benchmark may be candidate data for EXPLORATION, but not a
        # substitute for the independently accepted official price index.
        lookback = dates[-21:]
        try:
            index_closes = [_real(taiex_price_tminus1[d]) for d in lookback]
            if min(index_closes) <= 0:
                raise ValueError("Nonpositive index")
        except (KeyError, ValueError):
            pass
        else:
            labels["pre_relative_strength20_gt_taiex"] = (
                c[-1] / c[-21] - 1 > index_closes[-1] / index_closes[0] - 1
            )
    return {"state": "VALID_TMINUS1_EXPLORATORY", "version": FEATURE_SET_VERSION,
            "asof_date": dates[-1], "labels": labels,
            "market_relative_strength_provenance": "CANDIDATE_NOT_OFFICIALLY_ADMITTED",
            "formal_research_accepted": False,
            "warnings": ["UNADJUSTED_CORPORATE_ACTIONS_UNVERIFIED",
                         "HISTORIC_ISSUER_PIT_NOT_VERIFIED",
                         "VCP_IS_20X3_RULE_PROXY_NOT_MANUAL_CANONICAL_VCP"]}


def market_features_at_final_t(spot: Mapping[str, Mapping],
                               independently_known_sessions: Sequence[str],
                               t_day: str, *, t_session_finalized: bool = False) -> dict:
    """New candidate market regimes; always exploratory, not official acceptance.

    T price can be used ONLY after the final close to select a T+1 entry;
    not for intraday fills or same-day hindsight. NO forward fill on gaps.
    Source explicitly rejects total-return index identifiers.
    """
    empty = {k: None for k in BASE_REGISTRY if k.startswith("market_")}
    result = {"state": "UNKNOWN", "date": t_day, "labels": empty,
              "asof": "T_FINAL_CLOSE_FOR_NEXT_SESSION",
              "formal_market_source_accepted": False, "investable": False}
    sessions = list(independently_known_sessions)
    if (not sessions or sessions != sorted(set(sessions)) or
            t_day not in sessions):
        result["state"] = "UNKNOWN_INDEPENDENT_SESSION_PROOF"
        return result
    if not t_session_finalized:
        result["state"] = "UNKNOWN_T_CLOSE_NOT_FINAL"
        return result
    t = sessions.index(t_day)
    if t < 59:
        result["state"] = "UNKNOWN_MARKET_WARMUP"
        return result
    recent = sessions[:t + 1]
    values = []
    for date in recent:
        record = spot.get(date)
        if record is None:
            values.append(None)
            continue
        if record.get("kind") not in (
                "TWSE_TAIEX_SPOT_PRICE_CANDIDATE",
                "TWSE_TAIEX_SPOT_PRICE_OGD11755"):
            result["state"] = "UNKNOWN_NOT_SPOT_PRICE_SOURCE"
            return result
        try:
            close = _real(record["close"])
        except (ValueError, KeyError):
            result["state"] = "UNKNOWN_INVALID_INDEX_CLOSE"
            return result
        values.append(close if close > 0 else None)
    # At least 60 consecutive fully dated observations up to T. If an
    # earlier gap exists, reset SMA-seeded EMAs rather than silently filling.
    last_gap = max((i for i, v in enumerate(values) if v is None), default=-1)
    contiguous = values[last_gap + 1:]
    if len(contiguous) < 60:
        result["state"] = "UNKNOWN_MISSING_INDEX_DAY_OR_WARMUP"
        return result
    e5, e10, e20 = (_ema(contiguous, n) for n in (5, 10, 20))
    close = contiguous[-1]
    a, b, c = e5[-1], e10[-1], e20[-1]
    labels = {
        "market_ema5_up_5": a > e5[-6],
        "market_ema10_up_5": b > e10[-6],
        "market_ema20_up_5": c > e20[-6],
        "market_ema5_gt_ema10_gt_ema20": a > b > c,
        "market_price_gt_ema20_by1pct": close / c - 1 > .01,
        "market_price_lt_ema20_by1pct": close / c - 1 < -.01,
        "market_gt_ema5_and_ema5_up": close > a and a > e5[-6],
    }
    result.update({"state": "EXPLORATORY_CANDIDATE_SPOT_ONLY",
                   "labels": labels, "source_days_since_gap": len(contiguous),
                   "date": t_day, "asof": t_day})
    return result


def benjamini_hochberg(pvalues: Mapping[str, float]) -> dict[str, float]:
    """Multiple-comparison adjusted p-values, NOT an alpha admission rule."""
    values = []
    for name, raw in pvalues.items():
        p = _real(raw)
        if not 0 <= p <= 1:
            raise ValueError("Invalid p-value")
        values.append((name, p))
    ordered = sorted(values, key=lambda x: x[1])
    out: dict[str, float] = {}
    min_adj = 1.0
    m = len(ordered)
    for rank in range(m, 0, -1):
        name, p = ordered[rank - 1]
        min_adj = min(min_adj, p * m / rank)
        out[name] = min_adj
    return out
