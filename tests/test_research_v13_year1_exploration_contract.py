"""Synthetic, offline V1.3 original-price/expected-R study contract tests."""
import pytest
from research_backtest import v13_year1_exploration_contract as c


def test_only_prior_source_volume_baselines():
    assert c.volume_multipliers(200,100,150,400)==(2.0,4/3,0.5)
    assert c.source_volume_confirmation((2.0,4/3,0.5))
    assert not c.source_volume_confirmation((1.8,1.5,1.1))
    with pytest.raises(ValueError):
        c.volume_multipliers(300,0,100,100)


def test_all_positive_buckets_and_no_a_priori_linear_return_claim():
    assert [c.volume_bin(x) for x in (2,2.5,3,4,6)]==[
      "2.0-2.5x","2.5-3.0x","3.0-4.0x","4.0-6.0x","6.0x_plus"]
    with pytest.raises(ValueError):c.volume_bin(1.5)


def test_expected_R_scenario_means_no_profit_claim():
    assert c.hypothetical_net_R(100,97)==pytest.approx((-0.03-0.0038)/0.03)
    assert c.hypothetical_net_R(100,109)==pytest.approx((0.09-0.0038)/0.03)
    assert c.initial_stop_gap_exit(100,95,94)==95  # gap-through, not 97
    assert c.initial_stop_gap_exit(100,100,96)==pytest.approx(97)
    assert c.initial_stop_gap_exit(100,100,99) is None


def test_screener_is_not_allowed_to_assume_issuer_day_PIT_certification():
    g=c.result_quality_gate()
    assert g["complete_historic_issuer_pit_and_delisted_universe"] is False
    assert g["all_corporate_action_entitlements_verified"] is False
    assert g["actual_order_fills_or_5stock_portfolio_verified"] is False
    assert g["formal_investable_claim_allowed"] is False
    assert g["full_V12_dynamic_exit_simulator_computed"] is False


def test_all_frozen_20_pre_T_patterns_not_limited_to_old_seven():
    assert len(c.SOURCE_PRET_PATTERN_REGISTRY)==20
    assert len(set(c.SOURCE_PRET_PATTERN_REGISTRY))==20
    assert c.FIRST_SOURCE_YEAR1_SIGNALS==44883
    assert c.FIRST_SOURCE_CURRENT_ASOF_COMPANIES==1990
    assert c.FIRST_SOURCE_SIMULATED_FILLED==31037
