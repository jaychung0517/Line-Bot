import pytest
from decimal import Decimal as D
from research_backtest.synthetic_position_execution_ledger import State, Event, apply, mark, corporate_action

def test_no_fill_from_any_uncertain_or_special_state():
    s = State(D("1000"))
    for status in ("UNKNOWN", "HALTED", "NO_QUOTE", "PERIODIC", "ALTERED", "CLOSED"):
        with pytest.raises(ValueError):
            apply(s, Event("BUY", 10, D("10"), trading_state=status, independently_verified_fill=True))
    with pytest.raises(ValueError):
        apply(s, Event("BUY", 10, D("10"), trading_state="NORMAL_VERIFIED"))
    assert s == State(D("1000"))

def test_cost_and_partial_sale_preserve_cash_and_basis():
    s = apply(State(D("1000")), Event("BUY", 10, D("10"), D("1"), trading_state="NORMAL_VERIFIED", independently_verified_fill=True))
    assert (s.cash,s.shares,s.cost_basis)==(D("899"),10,D("101"))
    s = apply(s, Event("SELL", 4, D("12"), D("1"), D("0.5"), "NORMAL_VERIFIED", True))
    assert (s.cash,s.shares,s.cost_basis,s.realized)==(D("945.5"),6,D("60.6"),D("6.1"))
    assert mark(s,None,quote_verified=False)["equity"] is None
    assert mark(s,D("11"),quote_verified=True)["valuation"]=="MARK_ONLY_NOT_EXECUTABLE"

def test_fail_closed_on_invalid_fills_and_corporate_actions():
    s=State(D("100"))
    for event in (Event("BUY", 1, D("0"), trading_state="NORMAL_VERIFIED", independently_verified_fill=True),
                  Event("BUY", 100, D("10"), trading_state="NORMAL_VERIFIED", independently_verified_fill=True),
                  Event("SELL", 1, D("10"), trading_state="NORMAL_VERIFIED", independently_verified_fill=True)):
        with pytest.raises(ValueError):
            apply(s,event)
    with pytest.raises(ValueError):
        corporate_action(s,kind="SPLIT",verified_pit=False)
    with pytest.raises(NotImplementedError):
        corporate_action(s,kind="SPLIT",verified_pit=True)
