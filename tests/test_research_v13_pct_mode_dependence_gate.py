"""Synthetic no-network regression for fee/tax modeled % and event-set collapse."""
import csv
import hashlib
from pathlib import Path

import pytest

from research_backtest import v13_pct_mode_dependence_gate as m


def write_rows(path, records):
    with path.open("w", encoding="utf-8", newline="") as f:
        w=csv.DictWriter(f, fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)


def fixture(tmp_path):
    token=hashlib.sha256(b"fixed-exact-stock/T-events").hexdigest()
    entries=[]
    annual=[]
    for candidate in (14,15):
        for mode in sorted(m.MODES):
            entries.append({
                "candidate_id":candidate,
                "signal_cohort_sha256":token,
                "feature_count":3 if candidate==14 else 4,
                "feature_ids":"pre_x+pre_y+pre_z" if candidate==14 else "pre_x+pre_y+pre_z+redundant",
                "market_state":"market_gt_ema10",
                "stockpos":1,"volume_band":"[2,3)","mode":mode,
                "signals":120, "completed":80,"censored_or_nonentry":40,
                "completion_pct":round(100*80/120,4),
                "status_EXIT_SIMULATED":80,
                "status_NO_ENTRY":20,
                "status_INVALID_STRUCTURE":10,
                "status_INELIGIBLE_TARGET":8,
                "status_RIGHT_CENSORED":2,
                "mean_completed_old_model_net_pct":2.5,
                "median_completed_old_model_net_pct":0.4,
                "after_drop_top5pct_gains_mean_net_pct":1.0,
                "after_drop_top10pct_gains_mean_net_pct":0.5,
                "min_year_completed_net_pct":1.0,
                "all4_year_means_positive":True,
                "min_annual_closed":20,
                "strict_eligible_for_exploratory_ranking":True,
                "E3_legs_verified":False,"formal_PIT_or_OOS_accepted":False,
                "source_status":m.SOURCE_STATUS,
            })
            for year,mean in ((2022,1),(2023,2),(2024,3),(2025,4)):
                annual.append({
                    "candidate_id":candidate, "signal_cohort_sha256":token,
                    "mode":mode, "year":year, "signals":30,
                    "closed":20, "mean_completed_old_model_net_pct":mean,
                })
    a=tmp_path/"matrix.csv";b=tmp_path/"annual.csv"
    write_rows(a,entries);write_rows(b,annual)
    return a,b,entries,annual


def test_deduplicate_same_exact_event_set_not_claim_22_independent_strategies(tmp_path):
    a,b,*_=fixture(tmp_path)
    report,prior=m.audit_exit_percent_matrix(a,b)
    assert report["historic_legacy_signal_mode_rows"]==22
    assert report["distinct_exact_signal_sets"]==1
    assert report["distinct_signal_set_x_mode_comparisons"]==11
    assert report["top10_survivor_distinct_signal_sets"]==1
    assert report["top10_survivor_exit_modes"]==sorted(m.MODES)
    assert report["at_least_50pct_complete_simple_exit_tail5_candidates"]==4
    assert report["proven_stable_profitable_strategy"] is False
    assert not report["independent_OOS_verified"]
    assert all(p["feature_count"]==3 for p in prior)


def test_unclosed_denominator_is_not_zero_percent_return(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    events[0]["censored_or_nonentry"]=0
    write_rows(a,events)
    with pytest.raises(ValueError,match="denominator"):
        m.audit_exit_percent_matrix(a,b)


def test_r_column_forbidden_even_when_ranking_would_have_same_order(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    for e in events:e["net_R"]=999
    write_rows(a,events)
    with pytest.raises(ValueError,match="R is forbidden"):
        m.audit_exit_percent_matrix(a,b)


def test_top_tail_ablation_must_be_monotone_and_present(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    events[0]["after_drop_top10pct_gains_mean_net_pct"]=99
    write_rows(a,events)
    with pytest.raises(ValueError,match="ablation"):
        m.audit_exit_percent_matrix(a,b)


def test_reject_staged_execution_and_fake_official_acceptance(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    events[0]["E3_legs_verified"]=True
    write_rows(a,events)
    with pytest.raises(ValueError,match="E3 legs"):
        m.audit_exit_percent_matrix(a,b)
    events[0]["E3_legs_verified"]=False
    events[0]["formal_PIT_or_OOS_accepted"]=True
    write_rows(a,events)
    with pytest.raises(ValueError,match="certification"):
        m.audit_exit_percent_matrix(a,b)


def test_yearwise_counts_must_reconcile_and_no_duplicate_or_missing_years(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    annual[0]["closed"]=19
    write_rows(b,annual)
    with pytest.raises(ValueError,match="reconcile"):
        m.audit_exit_percent_matrix(a,b)
    annual[0]["closed"]=20
    annual.pop(1)
    write_rows(b,annual)
    with pytest.raises(ValueError,match="yearly"):
        m.audit_exit_percent_matrix(a,b)


def test_weighted_year_return_must_equal_completed_net_percent(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    events[0]["mean_completed_old_model_net_pct"]=3.0
    write_rows(a,events)
    with pytest.raises(ValueError,match="Weighted yearly"):
        m.audit_exit_percent_matrix(a,b)


def test_source_requires_exact_cohort_signature_and_all_modes(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    events[0]["signal_cohort_sha256"]="g"*64
    write_rows(a,events)
    with pytest.raises(ValueError,match="SHA256"):
        m.audit_exit_percent_matrix(a,b)
    events[0]["signal_cohort_sha256"]=events[1]["signal_cohort_sha256"]
    events.pop(0)
    write_rows(a,events)
    with pytest.raises(ValueError,match="Missing annual matrix or any"):
        m.audit_exit_percent_matrix(a,b)


def test_ineligible_target_is_not_a_censored_trade_and_status_counts_required(tmp_path):
    a,b,events,annual=fixture(tmp_path)
    events[0]["status_INELIGIBLE_TARGET"]=7
    write_rows(a,events)
    with pytest.raises(ValueError,match="status counts disagree"):
        m.audit_exit_percent_matrix(a,b)
