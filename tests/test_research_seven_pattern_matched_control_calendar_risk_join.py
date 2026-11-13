"""Fully offline synthetic tests for 16-code seven-pattern match adequacy risk join."""
import json
import pytest
from research_backtest import seven_pattern_matched_control_calendar_risk_join as m


def ev(code,day,patterns=()):
    row={"stock_id":code,"event_day":day}
    row.update({p:"True" if p in patterns else "False" for p in m.PATTERNS})
    return row

def cal(code,day,anchor=False,h1=False,h3=False,h5=False):
    return {
        "stock_id":code,"original_frozen_event_T":day,
        "T_on_original_source_observed_non_XTAI_saturday":str(anchor),
        "any_candidate_horizon_date_changes":str(h1 or h3 or h5),
        "candidate_Tplus1_date_changes":str(h1),
        "candidate_Tplus3_date_changes":str(h3),
        "candidate_Tplus5_date_changes":str(h5),
    }

def pair(group,code,day,status,control=None):
    return {"group":group,"stock_id":code,"event_day":day,
            "match_status":status,"control_day":control or ""}

def fixture():
    events=[
        ev("A","2012-02-02",("low_base","bullish_fvg")),
        ev("A","2012-02-04",("low_base",)),
    ]
    dates=[
        cal("A","2012-02-02",h3=True),
        cal("A","2012-02-04",anchor=True),
    ]
    pairs=[
        pair("ALL_EVENTS","A","2012-02-02","MATCHED","2012-02-10"),
        pair("low_base","A","2012-02-02","MATCHED","2012-02-10"),
        pair("bullish_fvg","A","2012-02-02","NO_VALID_CONTROL"),
        pair("ALL_EVENTS","A","2012-02-04","SOURCE_QA_EXCLUDED"),
        pair("low_base","A","2012-02-04","SOURCE_QA_EXCLUDED"),
    ]
    return events,pairs,dates

def test_frozen_source_sha_is_specific_and_noncommercial():
    assert m.PAIR_SHA=="c47f792d3e7cb14be0296f9950eb32e3168304c0ccd6d8cc8d90294dd0290b24"
    assert m.CAL_SHA=="c25e0ca77eff80103d0a41bb04eead10b7b73e38fbb7c1e52262ebac8cf0c1a7"
    assert m.PAIR_ARTIFACT==13942492513 and m.CAL_ARTIFACT==13993494627

def test_original_expected_groups_and_all_controls_locked():
    assert len(m.PATTERNS)==7
    assert m.EXPECTED["ALL_EVENTS"]==(2232,72,538,16)
    assert m.EXPECTED["prior_52w_breakout"]==(41,0,0,0)
    assert m.EXPECTED["prior_20d_breakout"]==(207,7,1,0)
    assert sum(m.EXPECTED_PAIR_STATUS.values())==3371
    assert m.EXPECTED_PAIR_STATUS["MATCHED"]==636

def test_join_is_comparable_cohort_count_not_return_reoptimization():
    g,ledger,states=m.group_report(*fixture())
    by={r["group"]:r for r in g}
    assert by["ALL_EVENTS"]["original_signals"]==2
    assert by["ALL_EVENTS"]["source_calendar_candidate_date_risk"]==2
    assert by["ALL_EVENTS"]["matched_nonspike_pairs"]==1
    assert by["ALL_EVENTS"]["matched_calendar_candidate_risk"]==1
    assert by["low_base"]["source_calendar_candidate_date_risk"]==2
    assert by["bullish_fvg"]["original_signals"]==1
    assert by["bullish_fvg"]["matched_nonspike_pairs"]==0
    assert by["bullish_fvg"]["matched_comparability_status"]=="NO_MATCHED_CONTROL_CANNOT_TEST_PATTERN"
    assert by["prior_52w_breakout"]["original_signals"]==0
    assert states["MATCHED"]==2
    assert len(ledger)==2
    assert ledger[1]["candidate_T_anchor_missing"] is True
    assert ledger[0]["matched_by_pattern_group"]=="low_base"
    assert ledger[0]["market_calendar_and_issuer_PIT_verified"] is False

def test_matched_pair_requires_control_and_real_frozen_event():
    a,b,c=fixture()
    b[0]["control_day"]=""
    with pytest.raises(ValueError,match="lacks dated"):m.group_report(a,b,c)
    a,b,c=fixture()
    b[0]["event_day"]="2099-01-01"
    with pytest.raises(ValueError,match="missing original event"):m.group_report(a,b,c)

def test_duplicate_or_wrong_group_pattern_membership_fails_closed():
    a,b,c=fixture()
    with pytest.raises(ValueError,match="repeated matched"):m.group_report(a,b+[b[0]],c)
    a,b,c=fixture()
    b[2]["group"]="spring_reclaim"
    with pytest.raises(ValueError,match="claims a signal"):m.group_report(a,b,c)

def test_missing_signal_in_calendar_or_pair_archive_fails_closed():
    a,b,c=fixture()
    with pytest.raises(ValueError,match="universes differ"):m.group_report(a,b,c[:1])
    a,b,c=fixture()
    with pytest.raises(ValueError,match="membership disagree"):m.group_report(a,b[:-1],c)

def test_invalid_boolean_or_outcome_not_silently_claimed_valid():
    a,b,c=fixture()
    c[1]["any_candidate_horizon_date_changes"]="unknown"
    with pytest.raises(ValueError,match="tri-state"):m.group_report(a,b,c)
    a,b,c=fixture()
    b[0]["match_status"]="IMPUTED_PROFIT"
    with pytest.raises(ValueError,match="Unknown matched-control"):m.group_report(a,b,c)

def test_only_source_pattern_flags_and_qa_not_provider_prices_exported():
    forbidden={"open","close","high","low","volume","pnl","win_rate",
               "tplus3_gross","gross_return","adjusted_profit"}
    assert not forbidden.intersection(m.SUMMARY_FIELDS)
    assert not forbidden.intersection(m.EVENT_FIELDS)
    assert "any_calendar_candidate_risk" in m.EVENT_FIELDS
    assert len(m.GROUPS)==8

def test_bad_original_archive_bytes_rejected_not_used_as_valid_zero_matches():
    with pytest.raises(ValueError,match="SHA"):
        m.compute(b"fake matched pairs",b"fake candidate")
    with pytest.raises(ValueError,match="SHA"):
        m.archive(b"bad","0"*64)

def test_deterministic_schema_and_private_group_output():
    content=m.csv_bytes(("group","matched_nonspike_pairs"),
        [{"group":"ALL_EVENTS","matched_nonspike_pairs":1}])
    assert content==b"group,matched_nonspike_pairs\nALL_EVENTS,1\n"
    assert json.loads(m.canonical({"status":"STOP_REVIEW_REQUIRED"}))["status"]=="STOP_REVIEW_REQUIRED"
