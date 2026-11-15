"""Synthetic / offline tests of sector-heat no-lookahead and source boundaries."""
import pytest
from research_backtest.v13_asof_sector_turnover_heat_contract import (
    asof_tminus1_sector_heat as heat,
    same_venue_sector_share as share,
    sector_share_excluding_signal_stock as exself,
    UNKNOWN,
)


def test_60_full_market_sessions_prior_to_Tminus1_only():
    series = [0.10]*60 + [0.20, 100.0, 100000.0]
    r = heat(series, 61)
    assert r["state"] == "HOT_1P5"
    assert r["heat_ratio"] == pytest.approx(2.0)
    assert r["prior_share"] == pytest.approx(0.20)
    assert not r["uses_current_T"] and not r["uses_future_Tplus1"]
    # Explosion-day turnover and following day can be arbitrarily large.
    series[61] = 0.00001
    series[62] = 1e20
    assert heat(series, 61) == r


def test_fixed_boundaries_no_lookahead():
    for prior, expected in ((0.079, "COLD_LT0P8"),
                            (0.080, "NORMAL"),
                            (0.119, "NORMAL"),
                            (0.120, "WARM_1P2"),
                            (0.149, "WARM_1P2"),
                            (0.150, "HOT_1P5")):
        result = heat([0.100]*60 + [prior, 0.9], 61)
        assert result["state"] == expected


def test_missing_pre_signal_market_day_is_unknown_no_imputation():
    series = [0.1]*60 + [0.15, 0.1]
    series[15] = None
    assert heat(series, 61)["state"] == UNKNOWN
    series[15] = 0.1
    series[60] = None
    assert heat(series, 61)["state"] == UNKNOWN
    assert heat([0.1]*60, 59)["state"] == UNKNOWN


def test_minimum_sector_contributors_and_coverage_are_fail_closed():
    series = [0.1]*62
    assert heat(series, 61, observed_constituents=4)["state"] == UNKNOWN
    assert heat(series, 61, stable_source_coverage=False)["state"] == UNKNOWN
    with pytest.raises(IndexError):
        heat(series, len(series))


def test_venue_share_is_not_net_buy_and_ex_self_audit():
    assert share(20, 100) == pytest.approx(0.20)
    assert exself(20, 100, 15) == pytest.approx(5/85)
    assert share(120, 100) is None
    assert share(1, 0) is None
    assert exself(20, 100, 21) is None
    assert exself(20, 20, 20) is None


def test_stock_snapshot_industry_is_never_certified_as_pit():
    result = heat([0.1]*62, 61)
    assert result["historical_PIT_validated"] is False
