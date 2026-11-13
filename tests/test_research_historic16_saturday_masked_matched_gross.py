"""No-network test: source-safe matched outcome and weekday mask reporting."""
import copy
import csv
import io
import json

import pytest

from research_backtest import historic16_saturday_masked_matched_gross as m


def pair(code="1111", date="2020-01-02", h1_event=0.02, h1_control=-0.01,
         control_day="2020-01-01"):
    d={
        "group":"ALL_EVENTS","stock_id":code,"event_day":date,
        "t_index":500,"match_status":"MATCHED",
        "control_day":control_day,
    }
    for h in (1,3,5):
        e = h1_event*h
        c = h1_control*h
        d[f"event_tplus{h}_gross"] = str(e)
        d[f"control_tplus{h}_gross"] = str(c)
        d[f"difference_tplus{h}_percentage_points"] = str(100*(e-c))
    return d


def test_one_paired_gross_diff_is_percentage_points_not_net_profit():
    r=m.metrics([pair()],3)
    assert r["gross_event_mean_pct"] == 6
    assert r["gross_control_mean_pct"] == -3
    assert r["event_minus_control_mean_pp"] == 9
    assert r["event_minus_control_positive_pairs_n"] == 1
    assert r["event_minus_control_positive_pairs_pct"] == 100
    assert r["event_minus_control_trimmed_10pct_mean_pp"] is None
    assert r["leave_one_historic_symbol_out_min_pp"] is None


def test_no_matched_controls_are_missing_not_zero_pct():
    r=m.metrics([],5)
    assert r["gross_event_mean_pct"] is None
    assert r["gross_control_mean_pct"] is None
    assert r["event_minus_control_mean_pp"] is None
    assert r["event_minus_control_median_pp"] is None
    assert r["number_of_distinct_historic_symbols"] == 0


def test_malformed_or_tampered_difference_fails_closed():
    r=pair()
    r["difference_tplus3_percentage_points"]="10.5"
    with pytest.raises(ValueError,match="inconsistent"):
        m.metrics([r],3)
    r=pair()
    del r["control_tplus1_gross"]
    with pytest.raises(ValueError,match="Missing"):
        m.metrics([r],1)


def test_trim_and_leave_one_stock_range_only_when_enough_matched_sources():
    records=[]
    for i in range(30):
        records.append(pair(code=f"{(i%5)+1000}",date=f"2020-02-{(i%27)+1:02d}",
                            h1_event=0.02 if i%2 else -0.01,
                            h1_control=0))
    r=m.metrics(records,1)
    assert r["event_minus_control_trimmed_10pct_mean_pp"] is not None
    assert r["leave_one_historic_symbol_out_min_pp"] is not None
    assert r["leave_one_historic_symbol_out_max_pp"] is not None
    assert r["number_of_distinct_historic_symbols"]==5


def test_synthetic_saturday_mask_excludes_both_event_and_control_leg():
    sample=[
        pair(code="1111",date="2012-02-04",control_day="2012-02-03"),
        pair(code="1112",date="2012-02-03",control_day="2012-02-04"),
        pair(code="1113",date="2012-02-03",control_day="2012-02-02"),
    ]
    risk={("1111","2012-02-04")}
    sat={"2012-02-04"}
    source_qualified=[r for r in sample
                      if (r["stock_id"],r["event_day"]) not in risk
                      and r["control_day"] not in sat]
    assert len(source_qualified)==1
    assert source_qualified[0]["stock_id"]=="1113"


def test_aggregate_csv_exact_fields_and_private_no_code_date_output():
    row={f:None for f in m.FIELDS}
    row.update(group="ALL_EVENTS",original_signal_cluster_gap_in_code_rows=0,
               horizon_source_rows=5,original_signal_count_after_cluster_gate=2232,
               source_QA_matched_pairs_original=538,
               matched_after_excluding_unverified_saturday_exposure_n=521,
               event_minus_control_mean_pp=1.458,
               no_market_calendar_issuer_pit_actions_or_fills_admitted=True,
               too_few_matched_pairs_for_pattern_inference=False)
    blob=m.csv_encode([row])
    reader=csv.DictReader(io.StringIO(blob.decode()))
    result=next(reader)
    assert result["event_minus_control_mean_pp"]=="1.458"
    assert tuple(reader.fieldnames)==m.FIELDS
    assert "1111" not in blob.decode()
    assert "2020-" not in blob.decode()


def test_csv_extra_private_column_refused():
    row={f:None for f in m.FIELDS}
    row["original_stock_id"]="1111"
    with pytest.raises(ValueError,match="source data exposure"):
        m.csv_encode([row])


def test_zip_cryptographic_pin_rejects_corruption_without_network():
    with pytest.raises(ValueError,match="SHA"):
        m.collect_risk(b"not-actual-github-zip",b"not-original-pinned-ledger")
    assert m.SATURDAY_ZIP_SHA.startswith("c25e")
    assert m.PATTERN_ZIP_SHA.startswith("c47f")


def test_quality_flags_horizons_and_gaps_frozen():
    assert m.HORIZONS==(1,3,5)
    assert m.GAPS==(0,10)
    assert m.EXPECTED_ORIGINAL_MATCHED==538
    assert m.EXPECTED_SATURDAY_EXPOSED_MATCHED==16
    assert m.EXPECTED_CONTROL_SATURDAY_ONLY==1
    assert m.EXPECTED_PAIR_ROWS==3371
    assert m.ORIGINAL_EVENTS==2232
    assert len(m.GROUPS)==8
