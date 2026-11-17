"""Fail-closed V1.3 cross-feature hypothesis and 11-exit coverage contract.

Pure offline research utilities. This is deliberately NOT a provider client,
stock scanner, strategy picker, execution simulator, portfolio optimizer, or
market-price acceptance engine. Study input rows come from owner-private,
SHA-verified derived archives. Positives from a combinatorial screen are
descriptive findings only; do not report them as validated alpha.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import comb, isfinite
from statistics import median
from typing import Iterable, Mapping, Sequence

MAIN_MODES = (
    "E0_EMA5", "E0_EMA10", "E1_EMA5", "E1_EMA10",
    "E2_EMA5", "E2_EMA10", "E3_EMA5", "E3_EMA10",
    "E4_NONE",
)
ABLATIONS = ("E3_LEGACY_EMA5", "E3_LEGACY_EMA10")
ALL_MODES = MAIN_MODES + ABLATIONS
VALID_YEARS = (2022, 2023, 2024, 2025)
COMPLETED = "EXIT_SIMULATED"
RESEARCH_STATUS = "EXPLORATORY_ONLY_UNACCEPTED_HISTORIC_PIT_AND_TAIEX"


@dataclass(frozen=True)
class Hypothesis:
    """Metadata only, no outcome-selected parameters."""
    pre_features: tuple[str, ...]
    market_filter: str
    stock_above_ema20: bool
    volume_bin: str


def number_of_hypotheses(
    n_features: int, max_order: int,
    n_market: int, n_stock_states: int = 2, n_volume_bins: int = 3,
    *, max_cells: int = 2_000_000
) -> int:
    """Bound the expansion before constructing a huge post-hoc grid."""
    if (not all(isinstance(x, int) and not isinstance(x, bool)
                for x in (n_features, max_order, n_market, n_stock_states,
                          n_volume_bins, max_cells)) or
            n_features < 1 or max_order < 1 or max_order > n_features or
            n_market < 1 or n_stock_states < 1 or n_volume_bins < 1 or
            max_cells < 1):
        raise ValueError("Invalid dimensions or maximum cell budget")
    total = sum(comb(n_features, k) for k in range(1, max_order + 1))
    total *= n_market * n_stock_states * n_volume_bins
    if total > max_cells:
        raise ValueError(f"{total} combinations exceeds preregistered budget")
    return total


def enumerate_hypotheses(
    feature_ids: Sequence[str], market_filters: Sequence[str],
    *, max_order: int = 3,
    volume_bins: Sequence[str] = ("[2,3)", "[3,5)", "[5,inf)"),
    max_cells: int = 2_000_000
) -> Iterable[Hypothesis]:
    """No outcome based search order or selective skipping."""
    features = tuple(feature_ids)
    filters = tuple(market_filters)
    vols = tuple(volume_bins)
    for group, name in ((features, "feature"), (filters, "market"),
                        (vols, "volume")):
        if not group or any(not isinstance(k, str) or not k.strip()
                            for k in group) or len(group) != len(set(group)):
            raise ValueError(f"Duplicate/invalid {name} values")
    number_of_hypotheses(
        len(features), max_order, len(filters), 2, len(vols),
        max_cells=max_cells)
    for k in range(1, max_order + 1):
        for featureset in combinations(features, k):
            for market in filters:
                for stockpos in (False, True):
                    for volume in vols:
                        yield Hypothesis(featureset, market, stockpos, volume)


def three_state_conjunction(values: Sequence[object]) -> bool | None:
    """False dominates, else unknown remains UNKNOWN, not false."""
    if not values:
        raise ValueError("Empty feature conjunction")
    if any(x is not True and x is not False and x is not None for x in values):
        raise ValueError("Feature must be True, False or None")
    if any(x is False for x in values):
        return False
    if any(x is None for x in values):
        return None
    return True


def checked_equivalent_net_pct(
    status: str, net_r: object, entry: object, initial_stop: object
) -> float | None:
    """Legacy derived completed-R conversion; never actual staged E3 fills.

    No-entry, right-censored, invalid etc. MUST remain null and cannot
    become a fabricated 0% return.
    """
    if status != COMPLETED:
        if net_r is not None:
            raise ValueError("Non-completed mode cannot contain realized R")
        return None
    try:
        r, buy, stop = float(net_r), float(entry), float(initial_stop)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Completed exit missing prices/R") from exc
    if not all(map(isfinite, (r, buy, stop))) or buy <= 0 or stop <= 0 or stop >= buy:
        raise ValueError("Invalid completed R0")
    return 100.0 * r * (buy - stop) / buy


def summarize_completed(
    signal_rows: Sequence[Mapping],
    *,
    min_signals: int = 120,
    min_closed: int = 60,
    min_per_full_year_signals: int = 15,
    min_per_full_year_closed: int = 10,
) -> dict:
    """One pre-specified hypothesis/policy. Keep original signal denominator.

    Each element: {"date": "YYYY-MM-DD", "status": ..., "net_pct": float|None}.
    The T-date cohort's year, not the eventual sell date, determines the year.
    May be used for 2022, 2023, 2024 and incomplete 2025 pre-Nov13.
    Missing/pending trades never enter the completed-only PnL mean.
    """
    if min(min_signals, min_closed, min_per_full_year_signals,
           min_per_full_year_closed) < 1:
        raise ValueError("Minimums must be positive")
    year = {y: {"events": 0, "completed": 0, "sum_pct": 0.0}
            for y in VALID_YEARS}
    completed = []
    for row in signal_rows:
        d = row.get("date")
        if not isinstance(d, str) or len(d) < 10 or not d[:4].isdigit():
            raise ValueError("Missing T signal date")
        y = int(d[:4])
        if y not in year:
            raise ValueError("Outside preregistered research window")
        if y == 2025 and d >= "2025-11-13":
            raise ValueError("2025 post Nov 12 lacks old 22 feature flags")
        status = row.get("status")
        p = row.get("net_pct")
        year[y]["events"] += 1
        if status == COMPLETED:
            try:
                val = float(p)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Completed mode missing net percent") from exc
            if not isfinite(val):
                raise ValueError("Nonfinite completed net percent")
            year[y]["completed"] += 1
            year[y]["sum_pct"] += val
            completed.append(val)
        elif p is not None:
            raise ValueError("Uncompleted event cannot be zero-filled")
    n = sum(x["events"] for x in year.values())
    c = len(completed)
    covers_full_years = all(
        year[y]["events"] >= min_per_full_year_signals and
        year[y]["completed"] >= min_per_full_year_closed
        for y in (2022, 2023, 2024)
    )
    supported = (n >= min_signals and c >= min_closed and covers_full_years)
    return {
        "signals": n, "completed": c, "not_completed": n - c,
        "completion_rate_pct": (100*c/n if n else None),
        "mean_closed_equiv_net_pct": (sum(completed)/c if c else None),
        "median_closed_equiv_net_pct": (median(completed) if c else None),
        "winrate_closed_pct": (100*sum(x>0 for x in completed)/c if c else None),
        "years": year,
        "coverage_eligible_not_alpha": supported,
        "formal_market_source_accepted": False,
        "corporate_actions_PIT_accepted": False,
        "full_fixed_capital_PnL_verified": False,
        "portfolio_MDD_verified": False,
        "research_state": RESEARCH_STATUS,
    }


def audit_all_modes_by_event(rows: Iterable[Mapping], *, expected_events: int) -> dict:
    """Keep 11 policies per (code, T); no cherry-picked mode denominators."""
    if not isinstance(expected_events, int) or expected_events < 1:
        raise ValueError("Expected event count must be frozen and positive")
    keys: dict[tuple[str, str], set[str]] = {}
    accepted = set(ALL_MODES)
    n = 0
    for row in rows:
        key = (row.get("code"), row.get("date"))
        mode = row.get("mode")
        if not all(isinstance(x, str) and x for x in key):
            raise ValueError("Invalid signal identity")
        if mode not in accepted:
            raise ValueError("Unknown exit mode")
        m = keys.setdefault(key, set())
        if mode in m:
            raise ValueError("Duplicate signal-policy row")
        m.add(mode)
        checked_equivalent_net_pct(
            row.get("status"), row.get("net_R"), row.get("entry"),
            row.get("initial_stop"))
        n += 1
    if len(keys) != expected_events or n != expected_events*len(accepted):
        raise ValueError("Frozen event count/cardinality mismatch")
    if any(m != accepted for m in keys.values()):
        raise ValueError("Missing mode for existing signal")
    return {
        "events": len(keys), "derived_mode_rows": n,
        "all_11_present": True, "formal_source_accepted": False,
        "research_state": RESEARCH_STATUS,
    }
