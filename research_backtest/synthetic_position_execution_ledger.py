"""Synthetic-only, no-fill-imputation position/cash ledger for research QA.

Not a strategy backtest. Never treats a missing quote, suspension, or special
auction as a filled trade. Explicit external execution evidence is mandatory.
"""
from dataclasses import dataclass, replace
from decimal import Decimal

D = Decimal
BLOCKED = frozenset({"HALTED", "NO_QUOTE", "PERIODIC", "ALTERED", "UNKNOWN", "CLOSED"})

@dataclass(frozen=True)
class State:
    cash: Decimal
    shares: int = 0
    cost_basis: Decimal = D("0")
    realized: Decimal = D("0")

@dataclass(frozen=True)
class Event:
    action: str
    shares: int
    execution_price: Decimal | None
    fee: Decimal = D("0")
    tax: Decimal = D("0")
    trading_state: str = "UNKNOWN"
    independently_verified_fill: bool = False

def apply(state: State, event: Event) -> State:
    """Apply only independently documented executions, else fail closed.

    No market data row, daily OHLC, synthetic limit touch, or auction result
    may be substituted for a verified fill. All monetary units are abstract.
    """
    if event.action not in {"BUY", "SELL"}:
        raise ValueError("invalid action")
    if not isinstance(event.shares, int) or isinstance(event.shares, bool) or event.shares <= 0:
        raise ValueError("invalid shares")
    if event.trading_state != "NORMAL_VERIFIED" or not event.independently_verified_fill:
        raise ValueError("execution evidence missing; no fill")
    p = event.execution_price
    if p is None or not p.is_finite() or p <= 0:
        raise ValueError("invalid execution price")
    if any(not x.is_finite() or x < 0 for x in (event.fee, event.tax)):
        raise ValueError("invalid fee or tax")
    gross = p * event.shares
    if event.action == "BUY":
        total = gross + event.fee + event.tax
        if state.cash < total:
            raise ValueError("insufficient cash")
        return replace(state, cash=state.cash-total, shares=state.shares+event.shares,
                       cost_basis=state.cost_basis+total)
    if event.shares > state.shares:
        raise ValueError("insufficient shares")
    allocated = state.cost_basis * D(event.shares) / D(state.shares)
    proceeds = gross - event.fee - event.tax
    if proceeds < 0:
        raise ValueError("negative net proceeds")
    return replace(state, cash=state.cash+proceeds, shares=state.shares-event.shares,
                   cost_basis=state.cost_basis-allocated,
                   realized=state.realized+proceeds-allocated)

def mark(state: State, official_close: Decimal | None, *, quote_verified: bool) -> dict:
    """Never turn absent/zero-priced quote into a zero return or liquidation."""
    if not quote_verified or official_close is None:
        return {"equity": None, "unrealized": None, "valuation": "NOT_VERIFIED"}
    if not official_close.is_finite() or official_close <= 0:
        raise ValueError("invalid positive official close")
    value = official_close * state.shares
    return {"equity": state.cash+value, "unrealized": value-state.cost_basis,
            "valuation": "MARK_ONLY_NOT_EXECUTABLE"}

def corporate_action(state: State, *, kind: str, verified_pit: bool) -> State:
    """Corporate actions cannot be guessed from adjusted historical prices."""
    if not verified_pit:
        raise ValueError("corporate action PIT/source unverified")
    raise NotImplementedError("requires original event-specific entitlement and effective date")
