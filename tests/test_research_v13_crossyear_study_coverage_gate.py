"""Synthetic no-network V1.3 study nonoverlap and scenario cardinality tests."""
import pytest
from research_backtest import v13_crossyear_study_coverage_gate as m

def make(day="2025-11-12",code="2330"):
    return [{"date":day,"code":code,"mode":mode} for mode in sorted(m.ALL_MODES)]

def test_2025_nov12_and_nov13_always_different_signal_windows():
    assert m.signal_cohort("2025-11-12")=="2025_pre_11_13"
    assert m.signal_cohort("2025-11-13")=="2025_11_13_to_2026_11_13"
    assert m.signal_cohort("2026-11-13")=="2025_11_13_to_2026_11_13"
    assert m.signal_cohort("2026-11-14") is None

def test_2022_2023_2024_study_cohorts_contiguous_nonoverlapping():
    assert [m.signal_cohort(x) for x in (
        "2022-12-31","2023-01-01","2024-01-01","2025-01-01")]==[
        "2022","2023","2024","2025_pre_11_13"
    ]
    with pytest.raises(ValueError):
        m.signal_cohort("2025-02-30")

def test_nine_main_policies_two_auxiliary_E3_controls():
    assert len(m.MAIN_MODES)==9
    assert len(m.ABLATION_MODES)==2
    assert "E4_NONE" in m.MAIN_MODES
    assert len(m.ALL_MODES)==11
    assert not any(x.startswith("E3_LEGACY") for x in m.MAIN_MODES)

def test_exact_eleven_required_each_code_T_and_no_duplicate():
    r=make()
    a=m.verify_research_coverage(r,cohort="2025_pre_11_13")
    assert a["signal_events"]==1 and a["derived_scenarios"]==11
    with pytest.raises(ValueError):
        m.verify_research_coverage(r[:-1],cohort="2025_pre_11_13")
    with pytest.raises(ValueError):
        m.verify_research_coverage(r+r[:1],cohort="2025_pre_11_13")
    with pytest.raises(ValueError):
        m.verify_research_coverage(make(day="2025-11-13"),cohort="2025_pre_11_13")

def test_source_only_not_pit_or_realized_pnl():
    r=m.verify_research_coverage(make(day="2023-05-03"),cohort="2023")
    assert r["historic_issuer_PIT_verified"] is False
    assert r["simulation_only"] is True
    with pytest.raises(ValueError):
        m.verify_research_coverage(make(day="2023-05-03"),cohort="2023",enforce_frozen_count=True)
