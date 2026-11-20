"""Net money / percent is the primary measure. R may not rank candidates."""
import pytest
from research_backtest import v13_net_money_primary_ranking_gate as m


def row(day, p, principal=60000, status="SIMULATED_EXIT", net_R=999):
    return {
        "signal_date": day, "status": status,
        "invested_principal_ntd": principal,
        "net_profit_ntd": p if status == "SIMULATED_EXIT" else None,
        "net_return_pct": 100*p/principal if status == "SIMULATED_EXIT" else None,
        "net_R": net_R,
    }


def flags():
    return {k: True for k in (
        "daily_cash_nav_verified", "historical_issuer_day_PIT_accepted",
        "corporate_actions_accepted", "official_taiex_history_accepted",
        "all_signals_and_unclosed_included", "fee_tax_by_leg_verified",
        "independent_oos_verified")}


def test_cash_amount_and_percent_required_for_completed_not_r_only():
    x = row("2023-01-01", 600)
    assert m.audit_money_row(x)["net_return_pct"] == pytest.approx(1)
    del x["net_profit_ntd"]
    with pytest.raises(ValueError, match="R cannot substitute"):
        m.audit_money_row(x)


def test_nonfilled_and_censored_events_do_not_become_zero_profit():
    x = row("2024-01-01", 0, status="RIGHT_CENSORED")
    assert m.audit_money_row(x)["net_return_pct"] is None
    x["net_profit_ntd"] = 0
    with pytest.raises(ValueError, match="must have null"):
        m.audit_money_row(x)


def test_money_percent_consistency_and_investment_principal():
    x = row("2025-01-01", 300)
    x["net_return_pct"] = 5.0
    with pytest.raises(ValueError, match="disagrees"):
        m.audit_money_row(x)
    x = row("2025-01-01", 300)
    x["invested_principal_ntd"] = 0
    with pytest.raises(ValueError, match="positive"):
        m.audit_money_row(x)


def test_exploratory_summary_preserves_unclosed_and_r_does_not_rank():
    x = m.exploratory_cohort([
        row("2022-04-02", 1200, net_R=-5),
        row("2022-04-03", -600, net_R=200),
        row("2022-04-04", 0, status="RIGHT_CENSORED"),
    ])
    y = x["years"]["2022"]
    assert y["signals"] == 3 and y["closed"] == 2 and y["unclosed"] == 1
    assert y["sum_completed_net_twd"] == pytest.approx(600)
    assert y["mean_completed_net_pct"] == pytest.approx(.5)
    assert x["net_R_rank_allowed"] is False
    assert x["formal_long_term_positive_return_proven"] is False


def test_full_portfolio_sources_pit_and_daily_nav_required():
    base = flags()
    p = dict(base,initial_equity_ntd=300000,
             portfolio_net_profit_ntd=3000,
             portfolio_total_return_pct=1,
             portfolio_max_drawdown_pct=-3,
             net_R=1000)
    assert m.verified_portfolio_ranking([p])[0]["portfolio_total_return_pct"] == 1
    p["daily_cash_nav_verified"] = False
    with pytest.raises(ValueError, match="cannot be ranked"):
        m.verified_portfolio_ranking([p])


def test_sort_by_net_return_and_drawdown_even_if_r_is_reverse():
    common = flags()
    a = dict(common,initial_equity_ntd=300000,
             portfolio_net_profit_ntd=9000,
             portfolio_total_return_pct=3,
             portfolio_max_drawdown_pct=-9, net_R=-1000, name="A")
    b = dict(common,initial_equity_ntd=300000,
             portfolio_net_profit_ntd=3000,
             portfolio_total_return_pct=1,
             portfolio_max_drawdown_pct=-1, net_R=99999, name="B")
    assert [x["name"] for x in m.verified_portfolio_ranking([b,a])] == ["A","B"]
    b.update(portfolio_net_profit_ntd=9000,portfolio_total_return_pct=3)
    assert [x["name"] for x in m.verified_portfolio_ranking([a,b])] == ["B","A"]
