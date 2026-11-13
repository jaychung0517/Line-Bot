"""No network, no provider credentials: issuer-weight/era response regressions."""
import csv
import io

import pytest

from research_backtest import historic16_issuer_equal_era_robustness as m


def fake(code, year, value, day="04-13"):
    d={"stock_id": code, "event_day": f"{year}-{day}"}
    for h in m.HORIZONS:
        d[f"event_tplus{h}_gross"]=str(value / 100)
    return d


def test_issuer_equal_does_not_get_confused_with_event_equal():
    rows=([fake("A","2019",4)]*20 + [fake("B","2019",-1)]*10
          + [fake("C","2019",-1)]*10)
    z=m.gross_metrics(rows,5)
    assert z["eligible_original_event_n"]==40
    assert z["historical_issuer_code_n"]==3
    assert z["historical_issuer_code_year_cluster_n"]==3
    assert z["largest_code_share_of_events_pct"]==50
    assert z["event_weighted_mean_gross_pct"]==1.5
    assert z["equal_code_mean_of_code_means_gross_pct"]==pytest.approx(.666667)
    assert z["equal_code_year_mean_of_code_year_means_gross_pct"]==pytest.approx(.666667)
    assert z["event_weighted_median_gross_pct"]==1.5
    assert z["event_weighted_trimmed10_gross_pct"]==1.5
    assert z["issuer_codes_with_positive_mean_n"]==1
    assert z["event_weighted_positive_gross_pct"]==50
    assert z["leave_one_issuer_code_out_event_weighted_min_pct"]==-1
    assert z["leave_one_issuer_code_out_event_weighted_max_pct"]==pytest.approx(2.333333)
    assert z["leave_one_issuer_code_out_equal_code_min_pct"]==-1
    assert z["leave_one_issuer_code_out_equal_code_max_pct"]==1.5


def test_issuer_year_cluster_equal_differs_when_year_concentration_differs():
    data = ([fake("A","2019",10)]*30
            + [fake("A","2020",-4)]*10
            + [fake("B","2019",-2)]*10
            + [fake("C","2019",-2)]*10)
    stats=m.gross_metrics(data,1)
    assert stats["eligible_original_event_n"]==60
    assert stats["historical_issuer_code_n"]==3
    assert stats["historical_issuer_code_year_cluster_n"]==4
    assert stats["event_weighted_mean_gross_pct"]==pytest.approx(3.333333)
    assert stats["equal_code_mean_of_code_means_gross_pct"]==pytest.approx(1.166667)
    assert stats["equal_code_year_mean_of_code_year_means_gross_pct"]==0.5


def test_fewer_than_20_events_does_not_publish_mean():
    rows=[fake("A","2019",20)]*19
    result=m.gross_metrics(rows,3)
    assert result["eligible_original_event_n"]==19
    assert result["equal_code_mean_of_code_means_gross_pct"] is None
    assert result["event_weighted_mean_gross_pct"] is None
    assert result["largest_code_share_of_events_pct"] is None
    assert result["outcome_suppressed_small_events_or_issuer_codes"] is True


def test_40_events_only_two_issuers_still_suppressed():
    rows=[fake("A","2019",20)]*20 + [fake("B","2020",-10)]*20
    out=m.gross_metrics(rows,5)
    assert out["eligible_original_event_n"]==40
    assert out["historical_issuer_code_n"]==2
    assert out["event_weighted_mean_gross_pct"] is None
    assert out["outcome_suppressed_small_events_or_issuer_codes"] is True


def test_zero_rows_missing_not_invented_zero_or_negative():
    z=m.gross_metrics([],1)
    assert z["eligible_original_event_n"]==0
    assert z["historical_issuer_code_n"]==0
    assert z["event_weighted_mean_gross_pct"] is None
    assert z["outcome_suppressed_small_events_or_issuer_codes"] is True


def test_bad_original_gross_values_fail_closed():
    for value in ("nan","inf","-1","cannot-parse"):
        rows=[fake("A","2019",1)]*21
        rows[0]={**rows[0],"event_tplus1_gross":value}
        with pytest.raises(ValueError, match="source|Nonfinite"):
            m.gross_metrics(rows,1)


def test_period_boundaries_do_not_look_at_returns():
    a=fake("A","2017",1,day="05-14")
    b=fake("A","2017",-100,day="05-15")
    c=fake("B","2019",80,day="12-31")
    d=fake("B","2020",-50,day="01-01")
    assert m.in_period(a,"PRE_2017_05_15")
    assert not m.in_period(a,"FROM_2017_05_15")
    assert m.in_period(b,"FROM_2017_05_15")
    assert m.in_period(b,"ERA_2017_2019")
    assert m.in_period(c,"ERA_2017_2019")
    assert m.in_period(d,"ERA_2020_2023")
    assert not m.in_period(d,"ERA_2017_2019")
    with pytest.raises(ValueError,match="Unknown"):
        m.in_period(d,"TUNE_FAVORED_YEAR")


def test_months_different_year_same_code_two_issuer_year_clusters():
    rows=[fake("A","2019",1)]*20+[fake("A","2020",2)]*20 + [fake("B","2020",1)]*20+[fake("C","2021",3)]*20
    z=m.gross_metrics(rows,3)
    assert z["historical_issuer_code_n"]==3
    assert z["historical_issuer_code_year_cluster_n"]==4
    assert z["equal_code_mean_of_code_means_gross_pct"]==pytest.approx(1.666667)
    assert z["equal_code_year_mean_of_code_year_means_gross_pct"]==1.75


def test_csv_aggregates_do_not_contain_private_issuer_dates_or_individual_returns():
    row={k:None for k in m.FIELDS}
    row.update(source_period="ALL_OBSERVED_SOURCE_2006_2023",
               calendar_sensitivity=m.CALENDAR_MASKS[0],
               frozen_signal_gap_source_rows=0,
               frozen_Tminus1_pattern_group="ALL_EVENTS",
               future_horizon_source_rows=5,
               eligible_original_event_n=1900,
               equal_code_mean_of_code_means_gross_pct=-.5,
               price_is_unadjusted_unfilled_source_only=True)
    out=m.csv_data([row])
    reader=csv.DictReader(io.StringIO(out.decode()))
    assert tuple(reader.fieldnames)==m.FIELDS
    assert next(reader)["equal_code_mean_of_code_means_gross_pct"]=="-0.5"
    assert "2330" not in out.decode()
    assert "2020-01-03" not in out.decode()
    row["event_day"]="2020-01-03"
    with pytest.raises(ValueError,match="Private"):
        m.csv_data([row])


def test_pinned_source_licenses_and_gate_cannot_be_bypassed_with_fake_archives():
    assert m.ORIGINAL_ZIP_SHA=="c47f792d3e7cb14be0296f9950eb32e3168304c0ccd6d8cc8d90294dd0290b24"
    assert m.SATURDAY_ZIP_SHA=="c25e0ca77eff80103d0a41bb04eead10b7b73e38fbb7c1e52262ebac8cf0c1a7"
    with pytest.raises(ValueError):
        m.source_inputs(b"tampered-saturday-zip", b"tampered-paired-signal-zip")


def test_all_original_analysis_axes_frozen_before_seeing_outcomes():
    assert m.GAPS==(0,10)
    assert m.HORIZONS==(1,3,5)
    assert len(m.GROUPS)==8
    assert len(m.PERIODS)==5
    assert len(m.CALENDAR_MASKS)==2
    assert m.MIN_EVENTS_REPORT==20
    assert m.MIN_ISSUERS_REPORT==3
