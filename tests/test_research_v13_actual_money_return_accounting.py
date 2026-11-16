"""Offline contract: R retained but percentage and fixed-principal TWD are primary.

No broker requests or actual market fills. All outcomes marked exploratory.
"""
import pytest

from research_backtest.v13_actual_money_return_accounting import (
    ALL_EXIT_IDS,MAIN_EXIT_IDS,
    TaiwanCostAssumption,affordable_shares,e3_sell_shares,
    e3_remaining_75_breakeven_price,realized_fixed_principal_trade,
    portfolio_slot_feasibility,
)


def cost_free():
    return TaiwanCostAssumption(
        list_commission_rate=0,commission_discount=0,
        minimum_order_commission_ntd=0,sell_stock_tax_rate=0,
        round_commission_up_to_ntd=False)


def test_same_plus_one_minus_one_R_can_be_negative_dollar_and_percent():
    # 2 identical 60k PRINCIPAL entries with different risk pct.
    a=realized_fixed_principal_trade(
        mode="E0_EMA5",entry_price=1000,initial_structure_stop=780,
        fixed_principal_ntd=60000,sell_fill_prices=[1220],costs=cost_free())
    b=realized_fixed_principal_trade(
        mode="E0_EMA5",entry_price=1000,initial_structure_stop=700,
        fixed_principal_ntd=60000,sell_fill_prices=[700],costs=cost_free())
    assert a["realized_net_R"]==pytest.approx(1)
    assert b["realized_net_R"]==pytest.approx(-1)
    assert a["net_return_pct"]==pytest.approx(22)
    assert b["net_return_pct"]==pytest.approx(-30)
    assert (a["net_return_pct"]+b["net_return_pct"])/2==pytest.approx(-4)
    assert a["net_profit_ntd"]+b["net_profit_ntd"]==pytest.approx(-4800)
    assert a["initial_risk_full_position_ntd_NOT_FIXED"]==60*220
    assert b["initial_risk_full_position_ntd_NOT_FIXED"]==60*300


def test_expensive_stock_e3_exact_quarters_and_oddlot_not_fractional():
    c=TaiwanCostAssumption()
    too_small=affordable_shares(10000,3000,c,e3_exact_quarters=True)
    assert too_small["status"].startswith("UNINVESTABLE")
    out=realized_fixed_principal_trade(
        mode="E3_EMA5",entry_price=2500,initial_structure_stop=2300,
        fixed_principal_ntd=60000,sell_fill_prices=[2800,3000,3100],costs=c)
    assert out["shares"]==20
    assert out["exit_shares"]==(5,5,10)
    assert out["sell_orders"]==3
    assert out["has_odd_lot"]
    assert out["buy_cash_ntd"]<=60000
    assert out["unused_principal_ntd"]>=0
    assert out["net_profit_ntd"]<out["gross_profit_ntd"]
    assert out["net_return_pct"]==pytest.approx(100*out["net_profit_ntd"]/out["buy_cash_ntd"])
    assert out["realized_net_R"]==pytest.approx(out["net_profit_ntd"]/(20*200))


def test_each_sell_order_pays_own_minimum_and_sell_tax():
    c=TaiwanCostAssumption(minimum_order_commission_ntd=20)
    split=realized_fixed_principal_trade(
        mode="E3_EMA10",entry_price=2500,initial_structure_stop=2300,
        fixed_principal_ntd=60000,sell_fill_prices=[2500,2500,2500],costs=c)
    whole=realized_fixed_principal_trade(
        mode="E3_EMA10",entry_price=2500,initial_structure_stop=2300,
        fixed_principal_ntd=60000,sell_fill_prices=[2500],costs=c)
    assert split["shares"]==whole["shares"]
    assert split["sell_orders"]==3 and whole["sell_orders"]==1
    assert split["net_profit_ntd"]<whole["net_profit_ntd"]


def test_e3_after_first_25_stop_cost_inclusive_remaining_75_not_first_profit():
    c=TaiwanCostAssumption()
    stop=e3_remaining_75_breakeven_price(2500,20,c,tick=5)
    assert stop>2500 and (stop/5).is_integer()
    remain=15
    need=remain*2500+15/20*c.commission(20*2500)
    assert c.sell_cash(remain,stop)>=need-1e-6
    first_then_stop=realized_fixed_principal_trade(
        mode="E3_EMA5",entry_price=2500,initial_structure_stop=2300,
        fixed_principal_ntd=60000,sell_fill_prices=[2800,2495],costs=c)
    assert first_then_stop["exit_shares"]==(5,15)
    assert first_then_stop["remaining_stop_gap_below_breakeven_reference"] is True
    assert first_then_stop["source_trade_fills_rights_PIT_not_verified"] is True


def test_e3_stop_before_first_target_and_no_exit_remains_censored():
    c=TaiwanCostAssumption()
    stop_first=realized_fixed_principal_trade(
        mode="E3_EMA5",entry_price=2500,initial_structure_stop=2300,
        fixed_principal_ntd=60000,sell_fill_prices=[2300],costs=c)
    assert stop_first["exit_shares"]==(20,)
    missing=realized_fixed_principal_trade(
        mode="E3_EMA5",entry_price=2500,initial_structure_stop=2300,
        fixed_principal_ntd=60000,sell_fill_prices=[],costs=c)
    assert missing["realized_net_R"] is None
    assert missing["net_profit_ntd"] is None
    assert missing["status"]=="RIGHT_CENSORED_OR_EXIT_FILLS_MISSING"


def test_unknown_modes_and_non_e3_partial_exits_fail():
    c=cost_free()
    assert len(MAIN_EXIT_IDS)==9 and len(ALL_EXIT_IDS)==11
    with pytest.raises(ValueError,match="Unknown"):
        realized_fixed_principal_trade(mode="E5_FAKE",entry_price=100,
            initial_structure_stop=95,fixed_principal_ntd=60000,
            sell_fill_prices=[110],costs=c)
    with pytest.raises(ValueError,match="one aggregated fill"):
        realized_fixed_principal_trade(mode="E0_EMA5",entry_price=100,
            initial_structure_stop=95,fixed_principal_ntd=60000,
            sell_fill_prices=[110,111],costs=c)
    with pytest.raises(ValueError,match="positive"):
        realized_fixed_principal_trade(mode="E0_EMA5",entry_price=100,
            initial_structure_stop=100,fixed_principal_ntd=60000,
            sell_fill_prices=[110],costs=c)
    with pytest.raises(ValueError,match="E3 needs"):
        e3_sell_shares(3,3)


def test_100_percent_available_cash_and_no_fixed_risk_budget():
    c=TaiwanCostAssumption()
    x=portfolio_slot_feasibility(starting_cash_ntd=300000,max_positions=5,
        entry_prices=[100,2500,1500,300,75],costs=c,e3_exact_quarters=True)
    assert x["max_exposure_fraction"]==1.0
    assert x["not_a_verified_portfolio_equity_curve"]
    assert x["no_fixed_ntd_risk_sizing"]
    assert x["spent_including_buy_fees_ntd"]<=300000
    assert x["cash_remaining_ntd"]>=0
    assert all(n>=4 and n%4==0 for n in x["buyable_shares_each"])
    for cap in (3,5,8,10):
        y=portfolio_slot_feasibility(starting_cash_ntd=300000,max_positions=cap,
            entry_prices=[100],costs=c)
        assert y["equal_nominal_slot_ntd"]==300000/cap
    with pytest.raises(ValueError):
        portfolio_slot_feasibility(starting_cash_ntd=300000,max_positions=12,
            entry_prices=[],costs=c)
