"""Synthetic offline QA for cross-combination V1.3 study contracts."""
from itertools import islice
import pytest
from research_backtest import v13_multi_feature_combo_coverage_gate as g


def test_full_22_up_to_triples_has_frozen_107580_cells():
    assert g.number_of_hypotheses(22, 3, 10) == 107580
    assert sum(1 for _ in g.enumerate_hypotheses(
        [f"pre_f{i:02d}" for i in range(22)],
        ["ALL"]+[f"M{i}" for i in range(9)])) == 107580
    assert g.number_of_hypotheses(22, 4, 10) == 546480
    with pytest.raises(ValueError):
        g.number_of_hypotheses(22, 6, 10)
    with pytest.raises(ValueError):
        g.number_of_hypotheses(22, 2, 10, max_cells=10)


def test_spec_ids_have_no_collisions_and_preserve_enumeration_order():
    specs = list(g.enumerate_hypotheses(
        ("pre_nr4","pre_nr7"), ("ALL", "M1"), max_order=2))
    assert len(specs)==18
    assert specs[0].pre_features == ("pre_nr4",)
    assert specs[-1].pre_features == ("pre_nr4","pre_nr7")
    with pytest.raises(ValueError):
        list(g.enumerate_hypotheses(("pre_nr4","pre_nr4"),("ALL",)))


def test_unknown_not_false_and_false_dominates():
    assert g.three_state_conjunction([True, True]) is True
    assert g.three_state_conjunction([True, None]) is None
    assert g.three_state_conjunction([False, None]) is False
    with pytest.raises(ValueError):
        g.three_state_conjunction([])
    with pytest.raises(ValueError):
        g.three_state_conjunction([0])


def test_completed_only_net_r_conversion_noncomplete_null():
    assert g.checked_equivalent_net_pct(
        "EXIT_SIMULATED", 1.0, 100.0, 97.0)==pytest.approx(3.0)
    assert g.checked_equivalent_net_pct(
        "RIGHT_CENSORED", None, None, None) is None
    with pytest.raises(ValueError):
        g.checked_equivalent_net_pct("NO_ENTRY", 0.0, None, None)
    with pytest.raises(ValueError):
        g.checked_equivalent_net_pct("EXIT_SIMULATED", .2, 10.0, 10.0)
    with pytest.raises(ValueError):
        g.checked_equivalent_net_pct("EXIT_SIMULATED", float("nan"), 10., 9.)


def test_coverage_uses_year_T_not_eventually_exit_date_and_keeps_nonclosed():
    rows=[]
    for year in (2022, 2023, 2024):
        rows += [
            {"date":f"{year}-05-09", "status":"EXIT_SIMULATED", "net_pct":1.0}
            for _ in range(10)
        ]
        rows += [
            {"date":f"{year}-05-09", "status":"NO_ENTRY", "net_pct":None}
            for _ in range(5)
        ]
    rows += [
        {"date":"2025-09-01", "status":"RIGHT_CENSORED","net_pct":None}
        for _ in range(75)
    ]
    out=g.summarize_completed(rows,min_closed=30)
    assert out["signals"]==120 and out["completed"]==30
    assert out["not_completed"]==90
    assert out["mean_closed_equiv_net_pct"]==pytest.approx(1)
    assert out["coverage_eligible_not_alpha"] is True
    assert out["formal_market_source_accepted"] is False
    assert out["portfolio_MDD_verified"] is False
    assert out["years"][2025]["completed"]==0


def test_no_year_hiding_without_sample_support():
    rows=(
        [{"date":"2022-06-01","status":"EXIT_SIMULATED","net_pct":5.0}]*10
        + [{"date":"2023-06-01","status":"EXIT_SIMULATED","net_pct":5.0}]*10
        + [{"date":"2024-06-01","status":"EXIT_SIMULATED","net_pct":-2.0}]*1
        + [{"date":"2025-10-01","status":"EXIT_SIMULATED","net_pct":20.0}]*100)
    out=g.summarize_completed(rows)
    assert out["mean_closed_equiv_net_pct"]>0
    assert out["coverage_eligible_not_alpha"] is False
    with pytest.raises(ValueError):
        g.summarize_completed([{"date":"2025-11-13","status":"NO_ENTRY","net_pct":None}])
    with pytest.raises(ValueError):
        g.summarize_completed([{"date":"2023-01-02","status":"NO_ENTRY","net_pct":0}])


def synthetic_mode_rows():
    for mode in g.ALL_MODES:
        yield {
            "code":"2330", "date":"2024-04-01", "mode":mode,
            "status":"EXIT_SIMULATED" if mode=="E0_EMA5" else "NO_ENTRY",
            "net_R": 1.0 if mode=="E0_EMA5" else None,
            "entry": 100 if mode=="E0_EMA5" else None,
            "initial_stop": 97 if mode=="E0_EMA5" else None,
        }


def test_all_11_modes_required_even_when_one_mode_is_no_entry():
    rows=list(synthetic_mode_rows())
    out=g.audit_all_modes_by_event(rows,expected_events=1)
    assert out["derived_mode_rows"]==11
    assert out["all_11_present"]
    with pytest.raises(ValueError):
        g.audit_all_modes_by_event(rows[:-1],expected_events=1)
    with pytest.raises(ValueError):
        g.audit_all_modes_by_event(rows+rows[:1],expected_events=1)
    with pytest.raises(ValueError):
        g.audit_all_modes_by_event(rows,expected_events=2)
    with pytest.raises(ValueError):
        g.audit_all_modes_by_event([dict(rows[0],mode="E9_BAD")]+rows[1:],expected_events=1)


def test_cannot_publish_fake_realized_percent_for_censored_e3():
    rows=list(synthetic_mode_rows())
    idx=g.ALL_MODES.index("E3_EMA5")
    rows[idx]["net_R"]=0
    with pytest.raises(ValueError):
        g.audit_all_modes_by_event(rows,expected_events=1)
