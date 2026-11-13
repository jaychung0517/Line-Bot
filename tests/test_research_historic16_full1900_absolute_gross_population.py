"""Synthetic-only full original 1900-gross outcome and selection-bias checks."""
import copy
import csv
import io
import math

import pytest

from research_backtest import historic16_full1900_absolute_gross_population as m


def event(i, *, strict=True, event_pct=1, patterns=None, risk=False):
    d = {
        "stock_id": "2330",
        "event_day": f"2019-01-{(i % 28) + 1:02d}",
        "t_index": i + 500,
        "strict_forward_source_qa_pass": "True" if strict else "False",
        "source_qa_pass": "True" if strict else "False",
        "forward10_observed": "True" if strict else "False",
        "forward_price_jump_8pct_flag": "False",
    }
    for h in m.HORIZONS:
        d[f"event_tplus{h}_gross"] = str(event_pct * h / 100.0)
    for group in m.GROUPS[1:]:
        d[group] = "True" if group in (patterns or []) else "False"
    return d


def test_gross_hurdle_is_more_demanding_than_zero_price_change():
    rows = [event(i, event_pct=0.5 if i < 10 else 0.2) for i in range(20)]
    stats=m.gross_metrics(rows,1)
    assert stats["source_horizon_priced_n"]==20
    assert stats["gross_event_positive_count"]==20
    assert stats["gross_event_positive_pct"]==100
    assert stats["gross_event_above_illustrative_cost_hurdle_n"]==10
    assert stats["gross_event_above_illustrative_cost_hurdle_pct"]==50
    assert stats["gross_event_mean_pct"]==0.35
    assert stats["gross_mean_minus_cost_hurdle_arithmetic_only_pct"]==-0.03
    assert stats["outcome_suppressed_due_to_n_lt_20"] is False


def test_large_negative_price_series_and_trim_not_turned_to_win_rate():
    xs=[event(i,event_pct=-3 if i<5 else 2) for i in range(30)]
    a=m.gross_metrics(xs,1)
    assert a["gross_event_mean_pct"]==pytest.approx(1.166667)
    assert a["gross_event_positive_count"]==25
    assert a["gross_event_10pct_trimmed_mean_pct"] is not None


def test_small_original_patterns_suppress_all_outcomes_without_leaking_rows():
    s=m.gross_metrics([event(i) for i in range(19)],5)
    assert s["source_horizon_priced_n"]==19
    assert s["gross_event_mean_pct"] is None
    assert s["gross_event_positive_count"] is None
    assert s["gross_event_above_illustrative_cost_hurdle_pct"] is None
    assert s["outcome_suppressed_due_to_n_lt_20"] is True


def test_zero_sample_is_missing_not_fake_zero_percent():
    s=m.gross_metrics([],3)
    assert s["source_horizon_priced_n"]==0
    assert s["gross_event_mean_pct"] is None
    assert s["gross_event_median_pct"] is None


def test_invalid_or_lookahead_unsupported_outcome_rejected():
    r=event(1)
    r["event_tplus3_gross"]="nan"
    with pytest.raises(ValueError,match="Nonfinite"):
        m.gross_metrics([r],3)
    r=event(1)
    del r["event_tplus3_gross"]
    with pytest.raises(ValueError,match="Missing"):
        m.gross_metrics([r],3)
    r=event(1)
    r["event_tplus3_gross"]="-1"
    with pytest.raises(ValueError,match="bounds"):
        m.gross_metrics([r],3)


def test_cohort_selection_uses_original_symbol_date_qa_not_future_returns():
    r=event(0)
    key=(r["stock_id"],r["event_day"])
    for cohort in m.COHORTS:
        assert isinstance(m.is_in_cohort(r,cohort,set(),set()),bool)
    assert m.is_in_cohort(r,"ALL_STRICT_SOURCE_QA",set(),set()) is True
    assert m.is_in_cohort(r,"ALL_STRICT_EXCLUDE_72_SATURDAY_RISK",{key},set()) is False
    assert m.is_in_cohort(r,"SINCE_2017_05_15_STRICT",set(),set()) is True
    assert m.is_in_cohort(r,"SINCE_2017_05_15_EXCLUDE_SATURDAY_RISK",{key},set()) is False
    assert m.is_in_cohort(r,"ORIGINAL_STRICT_MATCHED_WITH_CONTROL",set(),{key}) is True
    assert m.is_in_cohort(r,"ORIGINAL_STRICT_UNMATCHED_NO_CONTROL",set(),{key}) is False
    r["strict_forward_source_qa_pass"]="False"
    assert not any(m.is_in_cohort(r,c,set(),{key}) for c in m.COHORTS)


def test_expost_8pct_jump_exclusion_not_false_original_trade_feature():
    r=event(0)
    r["forward_price_jump_8pct_flag"]="True"
    assert m.is_in_cohort(r,"ALL_STRICT_SOURCE_QA",set(),set()) is True
    assert m.is_in_cohort(r,"ALL_STRICT_WITHOUT_8PCT_EXPOST_FORWARD_PRICE_JUMP",set(),set()) is False


def test_frozen_cohort_filters_for_2017_2018_2023_only():
    r=event(0)
    r["event_day"]="2017-05-14"
    assert m.is_in_cohort(r,"SINCE_2017_05_15_STRICT",set(),set()) is False
    r["event_day"]="2017-05-15"
    assert m.is_in_cohort(r,"SINCE_2017_05_15_STRICT",set(),set()) is True


def test_report_csv_aggregate_only_with_allowed_columns():
    r={k:None for k in m.FIELDS}
    r.update(cohort="ALL_STRICT_SOURCE_QA",
             original_signal_decluster_gap_in_observed_stock_bars=0,
             original_Tminus1_pattern_group="ALL_EVENTS",
             source_horizon_Tplus_stock_rows=1,
             cohort_strict_source_events_n=1900,
             source_horizon_priced_n=1900,
             gross_event_mean_pct=-0.218,
             observational_source_only_not_executable_PnL=True)
    b=m.csv_bytes([r])
    x=csv.DictReader(io.StringIO(b.decode()))
    assert tuple(x.fieldnames)==m.FIELDS
    assert next(x)["gross_event_mean_pct"]=="-0.218"
    assert "2330" not in b.decode()
    r["original_event_date"]="2019-01-01"
    with pytest.raises(ValueError,match="leaked"):
        m.csv_bytes([r])


def test_source_original_artifact_cannot_be_faked_or_swapped():
    with pytest.raises(ValueError):
        m.get_frozen(b"corrupted-calendar",b"corrupted-old-ledger")


def test_no_random_cost_tuning_or_market_pnl_promotions():
    assert m.ILLUSTRATIVE_ROUNDTRIP_GROSS_HURDLE_PCT==.38
    assert m.GAPS==(0,10)
    assert m.HORIZONS==(1,3,5)
    assert m.EXPECTED_STRICT==1900
    assert m.EXPECTED_QA_REJECT==314
    assert m.EXPECTED_CENSORED==18
    assert m.EXPECTED_MATCHED==538
    assert m.MIN_OUTCOME_REPORT_N==20
    assert len(m.GROUPS)==8
