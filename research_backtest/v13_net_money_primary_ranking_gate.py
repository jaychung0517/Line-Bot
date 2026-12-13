"""Money-first V1.3 strategy comparison contract.

Cash TWD, net return percent, full-portfolio return and drawdown are
primary. net_R is allowed in raw rows as OPTIONAL diagnostic ONLY and
is NEVER a sorting criterion. This does not manufacture unavailable
execution prices, partial E3 fills, daily NAV or acceptance of PIT.
"""
from __future__ import annotations

from collections import defaultdict
from math import isfinite
from statistics import median
from typing import Iterable, Mapping, Sequence

REALIZED_STATUSES = frozenset({"SIMULATED_EXIT", "EXIT_SIMULATED"})
UNKNOWN_STATUS = frozenset({
    "NO_ENTRY", "RIGHT_CENSORED", "UNKNOWN_SOURCE", "SOURCE_REVIEW_REQUIRED",
    "UNVERIFIED_HISTORICAL_TICK", "INVALID", "INVALID_SOURCE",
})


def _finite(v: object, label: str) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(label + " must be numeric") from exc
    if not isfinite(n):
        raise ValueError(label + " is nonfinite")
    return n


def audit_money_row(event: Mapping) -> dict:
    """Require actual assumed principal and fee/tax net trade PnL.

    Does not compute PnL from net R, even when R and stop distance exist.
    """
    s = event.get("status")
    if s not in REALIZED_STATUSES | UNKNOWN_STATUS:
        raise ValueError("Unknown execution status")
    money, pct = event.get("net_profit_ntd"), event.get("net_return_pct")
    if s in UNKNOWN_STATUS:
        if money is not None or pct is not None:
            raise ValueError("Unfilled/censored event must have null money and return")
        return {"completed": False, "net_profit_ntd": None, "net_return_pct": None}
    if money is None or pct is None:
        raise ValueError("Realized return must have both TWD and net percentage; R cannot substitute")
    x, y = _finite(money, "net_profit_ntd"), _finite(pct, "net_return_pct")
    budget = _finite(event.get("invested_principal_ntd"), "invested_principal_ntd")
    if budget <= 0:
        raise ValueError("Invested principal must be positive")
    if abs(y - 100.0 * x / budget) > 1e-5:
        raise ValueError("Net return percentage disagrees with actual fixed principal and TWD")
    return {"completed": True, "net_profit_ntd": x, "net_return_pct": y}


def exploratory_cohort(rows: Iterable[Mapping], *, earliest_year: int = 2017) -> dict:
    """All signal events in denominator; no completed-only ranking claims."""
    per_year: dict[int, dict] = defaultdict(
        lambda: {"signals": 0, "closed": 0, "unclosed": 0,
                 "sum_net_ntd_closed": 0.0, "closed_returns_pct": []}
    )
    for row in rows:
        day = row.get("signal_date")
        if not isinstance(day, str) or len(day) < 10 or not day[:4].isdigit():
            raise ValueError("Missing actual signal date")
        yr = int(day[:4])
        if yr < earliest_year:
            raise ValueError("Outside verified history window")
        outcome = audit_money_row(row)
        y = per_year[yr]
        y["signals"] += 1
        if outcome["completed"]:
            y["closed"] += 1
            y["sum_net_ntd_closed"] += outcome["net_profit_ntd"]
            y["closed_returns_pct"].append(outcome["net_return_pct"])
        else:
            y["unclosed"] += 1
    out = {}
    for year, v in sorted(per_year.items()):
        returns = v["closed_returns_pct"]
        out[str(year)] = {
            "signals": v["signals"], "closed": v["closed"],
            "unclosed": v["unclosed"],
            "mean_completed_net_pct": sum(returns)/len(returns) if returns else None,
            "median_completed_net_pct": median(returns) if returns else None,
            "sum_completed_net_twd": v["sum_net_ntd_closed"] if returns else None,
            "closed_only_selective_not_portfolio": True,
        }
    return {"years": out, "valid_event_denominator": sum(x["signals"] for x in out.values()),
            "official_market_pit_accepted": False, "full_cash_nav_verified": False,
            "formal_long_term_positive_return_proven": False,
            "primary_performance": ["net_return_pct", "net_profit_ntd",
                                    "portfolio_total_return_pct",
                                    "portfolio_max_drawdown_pct"],
            "net_R_rank_allowed": False}


def verified_portfolio_ranking(portfolios: Sequence[Mapping]) -> list[dict]:
    """Fail closed: no 'best strategy' until actual daily cash NAV & PIT.

    Ties broken with smaller MDD magnitude, then portfolio net TWD.
    Never use per-trade R or mean closed-only percent as ranking key.
    """
    results = []
    for item in portfolios:
        required_flags = ("daily_cash_nav_verified", "historical_issuer_day_PIT_accepted",
                          "corporate_actions_accepted", "official_taiex_history_accepted",
                          "all_signals_and_unclosed_included", "fee_tax_by_leg_verified",
                          "independent_oos_verified")
        if any(item.get(flag) is not True for flag in required_flags):
            raise ValueError("Portfolio cannot be ranked: source, executions or OOS not accepted")
        equity = _finite(item.get("initial_equity_ntd"), "initial_equity_ntd")
        pnl = _finite(item.get("portfolio_net_profit_ntd"), "portfolio_net_profit_ntd")
        pct = _finite(item.get("portfolio_total_return_pct"), "portfolio_total_return_pct")
        mdd = _finite(item.get("portfolio_max_drawdown_pct"), "portfolio_max_drawdown_pct")
        if equity <= 0 or mdd > 0 or mdd < -100 or abs(pct - 100*pnl/equity) > 1e-6:
            raise ValueError("Portfolio cash/PnL/drawdown arithmetic invalid")
        results.append(dict(item))
    return sorted(results, key=lambda x: (
        -float(x["portfolio_total_return_pct"]),
        -float(x["portfolio_max_drawdown_pct"]),
        -float(x["portfolio_net_profit_ntd"]),
    ))
