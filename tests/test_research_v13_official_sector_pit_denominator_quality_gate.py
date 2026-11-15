"""Synthetic source-free TPEx dated sector PIT and official turnover gates."""
import pytest
from research_backtest import v13_official_sector_pit_denominator_quality_gate as m


def test_documented_2025_pre_effective_sector_does_not_use_2026_snapshot():
    a=m.sector_snapshot_timegate("5443","2025-02-04","半導體業")
    assert a["status"]=="KNOWN_PRE_EFFECTIVE_SNAPSHOT_MISCLASSIFICATION"
    assert a["official_mismatch_evidence"][0]["prior_category"]=="光電業"
    assert a["historical_issuer_day_PIT_verified"] is False
    assert not a["may_promote_sector_strategy"]


def test_documented_2026_pre_effective_stock_category():
    a=m.sector_snapshot_timegate("6125","2026-02-02","電機機械")
    assert a["status"]=="KNOWN_PRE_EFFECTIVE_SNAPSHOT_MISCLASSIFICATION"
    assert a["official_mismatch_evidence"][0]["prior_category"]=="光電業"
    assert m.sector_snapshot_timegate("6125","2026-06-01","電機機械")[
        "status"]=="AFTER_ANNOUNCED_EFFECTIVE_DATE_NOT_FULL_PIT_PROVEN"


def test_do_not_backward_extrapolate_a_2025_announcement_to_2022():
    a=m.sector_snapshot_timegate("5443","2022-03-18","半導體業")
    assert a["status"]=="EARLIER_HISTORY_NEEDS_ISSUER_CATEGORY_INTERVALS"
    assert not a["official_mismatch_evidence"]


def test_unannounced_code_is_never_historic_pit_certified():
    a=m.sector_snapshot_timegate("2330","2022-01-03","半導體業")
    assert a["status"]=="NO_OFFICIAL_TRANSITION_EVIDENCE_NOT_PIT_CERTIFIED"
    assert a["historical_issuer_day_PIT_verified"] is False
    assert sum(map(len,[m.CHANGE_2025,m.CHANGE_2026]))==24


def test_venue_annual_money_over_official_causes_scope_failure():
    out=m.official_stock_turnover_denominator_gate("TPEX",2024,234535.27*1e8)
    assert out["status"]=="FAIL_DIFFERENT_SCOPE_OR_MAPPING"
    assert out["observed_to_official_pct"]==pytest.approx(100.86497,abs=0.02)
    assert out["official_daily_sector_denominator_verified"] is False


def test_annual_value_below_official_is_still_not_complete():
    out=m.official_stock_turnover_denominator_gate("TPEX",2022,143189.26*1e8)
    assert out["status"]=="REVIEW_INSUFFICIENT_FOR_COVERAGE_CERTIFICATION"
    assert out["observed_to_official_pct"]==pytest.approx(96.24,abs=0.01)
    assert not out["official_daily_sector_denominator_verified"]


def test_no_known_annual_denominator_is_unknown_never_zero():
    out=m.official_stock_turnover_denominator_gate("TWSE",2026,1e12)
    assert out["status"]=="UNKNOWN_OFFICIAL_ANNUAL_STOCK_DENOMINATOR"
    assert out["observed_to_official_pct"] is None
    with pytest.raises(ValueError):
        m.official_stock_turnover_denominator_gate("TPEX",2025,float("nan"))
    with pytest.raises(ValueError):
        m.sector_snapshot_timegate("invalid","2025-02-01","半導體業")
