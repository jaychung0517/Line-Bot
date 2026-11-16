"""V1.3 isolated, OFFLINE wave-target -> EMA exit hypothesis engine.

No broker/API or provider access. No lookahead: pivots must be confirmed by T;
T+1 entry and every EOD trailing change is usable only on the NEXT bar.
Daily OHLC cannot prove intraday order of stop and target: use stop-first
whenever both are touched intraday (unless target was already marketable at OPEN).
Partial limit-at-target fills are exploratory, never verified actual fills.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import math

from research_backtest.v13_actual_money_return_accounting import (
    ALL_EXIT_IDS,
    TaiwanCostAssumption,
    affordable_shares,
    e3_remaining_75_breakeven_price,
)
from research_backtest.v13_structural_dynamic_r_engine import Entry, choose_anchor


@dataclass(frozen=True)
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    ema5: Optional[float] = None
    ema10: Optional[float] = None
    unverified_corporate_action: bool = False
    halted_or_untradable: bool = False


@dataclass(frozen=True)
class ExitHypothesis:
    # Compare same entry/R0, only the trailing activation and profit taking.
    trail_after: str = "immediate"  # immediate / first / second / never
    trail_ema: int = 10            # 5 or 10; no post-entry parameter fitting
    sell_first: float = 0.0        # share of ORIGINAL position
    sell_second: float = 0.0
    progress_day: int = 3
    minimum_progress_R: float = 0.0
    buy_fee: float = 0.000399      # illustrative 2.8-discount commission
    sell_fee: float = 0.000399
    sell_tax: float = 0.003        # standard Taiwan stock sale tax, not day trade
    # E3 opt-in only: after FIRST actual 25% target sale, protect each
    # remaining share at fee-and-tax-inclusive break-even, not entry alone.
    breakeven_after_first_partial: bool = False
    tick_size: Optional[float] = None  # Explicit historical market/price tier tick.


def validate_policy(p: ExitHypothesis) -> None:
    if p.trail_after not in {"immediate", "first", "second", "never"}:
        raise ValueError("Invalid trail activation")
    if p.trail_ema not in {5, 10} or p.progress_day < 2:
        raise ValueError("Invalid EMA or progress day")
    if not all(math.isfinite(x) for x in (
        p.sell_first, p.sell_second, p.minimum_progress_R,
        p.buy_fee, p.sell_fee, p.sell_tax
    )):
        raise ValueError("Nonfinite policy")
    if min(p.sell_first, p.sell_second, p.buy_fee, p.sell_fee, p.sell_tax) < 0:
        raise ValueError("Negative fraction/cost")
    if p.sell_first + p.sell_second >= 1:
        raise ValueError("Must retain a position after target 2 for EMA exit")
    if any(x >= .1 for x in (p.buy_fee, p.sell_fee, p.sell_tax)):
        raise ValueError("Out-of-range costs")
    if type(p.breakeven_after_first_partial) is not bool:
        raise ValueError("Break-even flag must be boolean")
    if p.tick_size is not None and (not math.isfinite(p.tick_size) or p.tick_size <= 0):
        raise ValueError("Invalid historical tick size")
    if p.breakeven_after_first_partial and not (
        p.trail_after == "second" and p.sell_first > 0 and p.sell_second > 0
        and p.tick_size is not None
    ):
        raise ValueError("Cost break-even requires E3, both partial sells and an explicit tick")


def cost_inclusive_breakeven_price(entry: float, p: ExitHypothesis) -> float:
    """Remaining tranche net sale proceeds cover its allocated buy/sell fees/tax.

    First target profits are NOT used to subsidize remaining shares. Round UP
    to a valid tick for a theoretical <=0 net loss per remaining share, if
    an orderly fill at the protective price actually occurs.
    """
    validate_policy(p)
    if not math.isfinite(entry) or entry <= 0 or p.tick_size is None:
        raise ValueError("Valid entry and historical tick required")
    raw = entry * (1 + p.buy_fee) / (1 - p.sell_fee - p.sell_tax)
    ticks = math.ceil(raw / p.tick_size - 1e-10)
    return round(ticks * p.tick_size, 10)


def validate_bar(b: Bar) -> None:
    v = (b.open, b.high, b.low, b.close)
    if not all(math.isfinite(x) and x > 0 for x in v):
        raise ValueError("Nonpositive/nonfinite OHLC")
    if b.high < max(b.open, b.close) or b.low > min(b.open, b.close):
        raise ValueError("Inconsistent original OHLC")


def confirmed_wave_targets(asof_bars: list[Bar], entry: float, flank: int = 2):
    """Return (latest confirmed overhead swing high, second-previous if higher).

    Two RIGHT-hand bars must have already closed by T; no future pivots.
    Preserve chronological order: never sort peaks to invent an attractive
    target sequence. Missing/non-ascending target 2 remains None.
    """
    if flank < 1 or not math.isfinite(entry) or entry <= 0:
        raise ValueError("Invalid pivot settings")
    for b in asof_bars:
        validate_bar(b)
    if any(a.date >= b.date for a, b in zip(asof_bars, asof_bars[1:])):
        raise ValueError("T history out of order")
    pivots = []
    for i in range(flank, len(asof_bars) - flank):
        h = asof_bars[i].high
        if all(h > asof_bars[j].high for j in range(i-flank, i+flank+1) if j != i):
            pivots.append((asof_bars[i].date, h))
    if not pivots:
        return None, None, {"reason": "NO_CONFIRMED_PIVOT", "pivots": 0}
    previous = pivots[-1][1]
    if previous <= entry:
        return None, None, {"reason": "PREVIOUS_HIGH_NOT_OVERHEAD", "pivots": len(pivots)}
    older = pivots[-2][1] if len(pivots) > 1 else None
    second = older if older is not None and older > previous else None
    return previous, second, {
        "reason": "TWO_ASCENDING_TARGETS" if second else "ONLY_FIRST_USABLE",
        "pivots": len(pivots), "first_pivot_date": pivots[-1][0],
        "second_pivot_date": pivots[-2][0] if second else None,
    }


def _result(status, reason, *, entry=None, initial_stop=None,
            target1=None, target2=None, net_R=None, held=0, remaining=1.0,
            realized_cash=0.0, exit_date=None, exit_price=None, trades=None,
            stop_log=None, provenance=None):
    return dict(status=status, reason=reason, entry=entry, initial_stop=initial_stop,
                target1=target1, target2=target2, net_R=net_R, held_days=held,
                remaining_fraction=round(remaining, 10),
                realized_cash_per_initial_share=realized_cash,
                exit_date=exit_date, exit_price=exit_price,
                trades=trades or [], stop_log=stop_log or [],
                target_provenance=provenance or {},
                investable=False, warning="EXPLORATORY_OHLC_UNVERIFIED_LIMIT_FILLS_AND_CORPORATE_LEDGER")


@dataclass(frozen=True)
class _FixedPrincipal:
    mode: str
    principal_ntd: float
    costs: TaiwanCostAssumption


def replay_fixed_principal(
    spec: Entry, asof_bars: list[Bar], next_bars: list[Bar], *,
    mode: str, principal_ntd: float, costs: TaiwanCostAssumption,
    tick_size: Optional[float] = None, minimum_progress_R: float = 0.0,
):
    """Replay one preregistered variant with whole shares and per-order costs.

    OHLC fills are modeled. The caller supplies verified per-session inputs,
    an applicable break-even price tick for E3, and the test principal.
    """
    if mode not in ALL_EXIT_IDS:
        raise ValueError("Unknown E0..E4 exit mode")
    if not math.isfinite(principal_ntd) or principal_ntd <= 0:
        raise ValueError("Fixed principal must be positive")
    costs.validate()
    e3 = mode.startswith("E3_")
    use_breakeven = mode in {"E3_EMA5", "E3_EMA10"}
    activation = {
        "E0": "immediate", "E1": "first", "E2": "second",
        "E3": "second", "E4": "never",
    }
    policy = ExitHypothesis(
        trail_after=activation[mode.split("_")[0]],
        trail_ema=5 if mode.endswith("EMA5") else 10,
        sell_first=.25 if e3 else 0.0,
        sell_second=.25 if e3 else 0.0,
        minimum_progress_R=minimum_progress_R,
        breakeven_after_first_partial=use_breakeven,
        tick_size=tick_size,
    )
    outcome = simulate(
        spec, asof_bars, next_bars, policy,
        _execution=_FixedPrincipal(mode, principal_ntd, costs),
    )
    return {
        "mode": mode, "fixed_principal_ntd": principal_ntd,
        "net_return_pct": None, "net_profit_ntd": None, **outcome,
    }


def simulate(spec: Entry, asof_bars: list[Bar],
             next_bars: list[Bar], p: ExitHypothesis = ExitHypothesis(),
             *, _execution: Optional[_FixedPrincipal] = None):
    """Paired experimental exit variants, same T+1 entry and structural R0.

    End of observation with shares still held is RIGHT_CENSORED: never
    convert mark-to-market or partial cash into a completed-trade net R.
    """
    validate_policy(p)
    if not asof_bars:
        raise ValueError("T completed history required")
    if any(a.date >= b.date for a, b in zip(next_bars, next_bars[1:])):
        raise ValueError("Future source dates out of order")
    if next_bars and next_bars[0].date <= asof_bars[-1].date:
        raise ValueError("Entry must be after completed T")
    if not next_bars:
        return _result("RIGHT_CENSORED", "NO_TPLUS1")
    first = next_bars[0]
    if first.halted_or_untradable or first.unverified_corporate_action:
        return _result("UNCERTAIN_NO_ENTRY", "ENTRY_UNTRADEABLE_OR_ACTION")
    validate_bar(first)
    if first.open > spec.signal_close*(1 + spec.breakaway_gap_skip):
        return _result("NO_ENTRY", "OPEN_GAP_GT_SKIP")
    if first.open > spec.signal_close*(1 + spec.limit_premium):
        return _result("NO_ENTRY", "OPEN_ABOVE_LIMIT_NOT_GUARANTEED")
    entry = first.open
    try:
        initial_stop, anchor_type = choose_anchor(entry, spec)
    except ValueError:
        return _result("INVALID_STRUCTURE", "NO_VALID_PREENTRY_R0")
    risk = entry - initial_stop
    if risk <= 0:
        return _result("INVALID_STRUCTURE", "NONPOSITIVE_R0")
    target1, target2, provenance = confirmed_wave_targets(asof_bars, entry)
    if p.trail_after in {"first", "second"} and target1 is None:
        return _result("INELIGIBLE_TARGET", "FIRST_PRIOR_WAVE_NOT_OVERHEAD",
                       entry=entry, initial_stop=initial_stop, provenance=provenance)
    if p.trail_after == "second" and target2 is None:
        return _result("INELIGIBLE_TARGET", "SECOND_PRIOR_WAVE_NOT_ASCENDING",
                       entry=entry, initial_stop=initial_stop,
                       target1=target1, provenance=provenance)
    if p.sell_first and target1 is None or p.sell_second and target2 is None:
        return _result("INELIGIBLE_TARGET", "PARTIAL_TARGET_NOT_AVAILABLE",
                       entry=entry, initial_stop=initial_stop,
                       target1=target1, target2=target2, provenance=provenance)

    allocation = None
    costs = None
    shares = 0
    if _execution is not None:
        costs = _execution.costs
        allocation = affordable_shares(
            _execution.principal_ntd, entry, costs,
            e3_exact_quarters=_execution.mode.startswith("E3_"),
        )
        shares = allocation["shares"]
        if not shares:
            return _result(
                "UNINVESTABLE", allocation["status"], entry=entry,
                initial_stop=initial_stop, target1=target1, target2=target2,
                remaining=0.0, provenance=provenance,
            ) | {"allocation": allocation, "remaining_shares": 0}

    breakeven = None
    if p.breakeven_after_first_partial:
        if costs is None:
            breakeven = cost_inclusive_breakeven_price(entry, p)
        else:
            breakeven = e3_remaining_75_breakeven_price(
                entry, shares, costs, tick=p.tick_size,
            )
    if breakeven is not None:
        provenance = {**provenance, "E3_cost_breakeven_price": breakeven,
                      "E3_breakeven_active_only_after_first_sale": True}
    rem, cash, stop, touched1, touched2 = 1.0, 0.0, initial_stop, False, False
    first_partial_sold = False
    due_time, trades, stop_log = False, [], []

    def finish(status, reason, **kwargs):
        result = _result(status, reason, **kwargs)
        if allocation is None:
            return result
        result["allocation"] = allocation
        result["entry_date"] = first.date
        result["remaining_shares"] = remaining_shares
        pnl = sum(trade["net_profit_ntd"] for trade in trades)
        result["realized_pnl_to_date_ntd"] = pnl
        if status == "SIMULATED_EXIT" and remaining_shares == 0:
            result["net_profit_ntd"] = pnl
            result["net_return_pct"] = 100 * pnl / allocation["buy_cash_ntd"]
        return result

    remaining_shares = shares

    def sell(day, price, fraction, why):
        nonlocal rem, cash, remaining_shares
        f = min(rem, fraction)
        if f <= 1e-12:
            return 0.0
        trade = {"date": day, "reason": why, "price": price,
                 "fraction_of_initial": round(f, 10)}
        if costs is None:
            net = f*((price-entry) - p.buy_fee*entry - (p.sell_fee+p.sell_tax)*price)
        else:
            units = remaining_shares if f == rem else shares // 4
            gross = units * price
            commission = costs.commission(gross)
            tax = gross * costs.sell_stock_tax_rate
            proceeds = gross - commission - tax
            pnl = proceeds - units / shares * allocation["buy_cash_ntd"]
            trade.update(shares=units, sell_commission_ntd=commission,
                         sell_tax_ntd=tax, net_proceeds_ntd=proceeds, net_profit_ntd=pnl)
            remaining_shares -= units
            net = pnl / shares
        cash += net
        rem = max(0.0, rem-f)
        trades.append({**trade, "net_cash": net})
        return f

    def touch_targets(day, observed):
        nonlocal touched1, touched2, first_partial_sold
        if target1 is not None and not touched1 and observed >= target1:
            touched1 = True
            sold = sell(day, target1, p.sell_first, "TARGET1_LIMIT_ASSUMED")
            if sold > 0:
                first_partial_sold = True
        if target2 is not None and touched1 and not touched2 and observed >= target2:
            touched2 = True
            sell(day, target2, p.sell_second, "TARGET2_LIMIT_ASSUMED")

    for held, b in enumerate(next_bars, 1):
        if b.halted_or_untradable or b.unverified_corporate_action:
            return finish("RIGHT_CENSORED", "UNVERIFIED_ACTION_OR_HALT",
                entry=entry, initial_stop=initial_stop, target1=target1,
                target2=target2, held=held-1, remaining=rem,
                realized_cash=cash, trades=trades, stop_log=stop_log,
                provenance=provenance)
        validate_bar(b)
        if due_time or b.open <= stop:
            why = "DAY3_CONDITIONAL_NEXT_OPEN" if due_time else "GAP_THROUGH_STOP"
            if b.open <= stop:
                why = "GAP_THROUGH_STOP_AT_OPEN"
            sell(b.date, b.open, rem, why)
            return finish("SIMULATED_EXIT", why, entry=entry,
                initial_stop=initial_stop, target1=target1, target2=target2,
                net_R=cash/risk, held=held, remaining=rem, realized_cash=cash,
                exit_date=b.date, exit_price=b.open,
                trades=trades, stop_log=stop_log, provenance=provenance)
        # The original proportional-cost comparison arms at OPEN if marketable.
        # Fixed-principal E3 applies the new protection from the next session
        # regardless of when the first target fills.
        had_first_sale_at_open = first_partial_sold
        touch_targets(b.date, b.open)
        if (_execution is None and breakeven is not None and first_partial_sold
                and not had_first_sale_at_open):
            stop = max(stop, breakeven)
        if b.low <= stop:
            # Low/high order unknown. Conservative stop-before-intraday-target.
            stop_reason = ("E3_COST_BREAKEVEN_STOP"
                           if breakeven is not None and first_partial_sold
                           and math.isclose(stop, breakeven, abs_tol=1e-9)
                           else "STOP_FIRST_IF_INTRADAY_AMBIGUOUS")
            sell(b.date, stop, rem, stop_reason)
            return finish("SIMULATED_EXIT", stop_reason,
                entry=entry, initial_stop=initial_stop, target1=target1,
                target2=target2, net_R=cash/risk, held=held, remaining=rem,
                realized_cash=cash, exit_date=b.date, exit_price=stop,
                trades=trades, stop_log=stop_log, provenance=provenance)
        # Only now can high be credited as target reach, not necessarily filled.
        touch_targets(b.date, b.high)
        active = (p.trail_after == "immediate" or
                  p.trail_after == "first" and touched1 or
                  p.trail_after == "second" and touched2)
        next_stop = stop
        if breakeven is not None and first_partial_sold:
            # Target1 must be ASSUMED FILLED; merely crossing a high is not
            # a verified real-world execution. EOD change takes effect T+1.
            next_stop = max(next_stop, breakeven)
        value = b.ema5 if p.trail_ema == 5 else b.ema10
        if active and value is not None:
            if not math.isfinite(value) or value <= 0:
                raise ValueError("Invalid EOD EMA input")
            if stop < value < b.close:
                next_stop = max(next_stop, value)
        # The newly confirmed defense is effective only NEXT session.
        stop_log.append({"date": b.date, "held": held, "stop_today": stop,
                         "stop_next": next_stop, "first_hit": touched1,
                         "second_hit": touched2,
                         "first_partial_assumed_sold": first_partial_sold,
                         "cost_breakeven_price": breakeven,
                         "E3_protection_effective_next_session":
                             breakeven is not None and first_partial_sold})
        stop = next_stop
        if held == p.progress_day:
            if costs is None:
                estimated_net = cash + rem*((b.close-entry) -
                    p.buy_fee*entry - (p.sell_fee+p.sell_tax)*b.close)
            else:
                proceeds = costs.sell_cash(remaining_shares, b.close)
                basis = allocation["buy_cash_ntd"] * remaining_shares / shares
                estimated_net = cash + (proceeds - basis) / shares
            if estimated_net/risk <= p.minimum_progress_R:
                due_time = True

    return finish("RIGHT_CENSORED", "NEXT_SESSION_REQUIRED",
        entry=entry, initial_stop=initial_stop, target1=target1,
        target2=target2, held=len(next_bars), remaining=rem,
        realized_cash=cash, trades=trades, stop_log=stop_log,
        provenance=provenance)


EXPLORATORY_ONLY = "NO_PIT_RIGHTS_TRUE_LIMIT_FILLS_OR_FORWARD_OOS_VALIDATION"
