"""Synthetic-only cluster and unadjusted-price diagnostics on verified prior sources."""
from __future__ import annotations

import datetime as dt
import pytest
from research_backtest.eight_matched_cluster_price_continuity import (
    GAPS, LOCKS, JUMP_DIAGNOSTIC, PINNED,
    keep_earliest_per_ticker, maximum_path_discontinuity,
    summarize, csv_body,
)


def synthetic_events():
    start=dt.date(2020,1,1)
    seq=[dict(date=(start+dt.timedelta(days=i)).isoformat(),
              open=100.0,close=100.0) for i in range(900)]
    index={r["date"]:i for i,r in enumerate(seq)}
    rows=[dict(group="ALL_EVENTS",stock_id="1101",
               event_day=seq[i]["date"]) for i in range(875)]
    return rows, {"1101":(seq,index)}


def test_cluster_rule_only_earliest_date_not_price_or_future_return():
    rows,market=synthetic_events()
    for gap,n in ((0,875),(5,146),(10,80),(20,42)):
        selected=keep_earliest_per_ticker(rows,market,gap)
        assert len(selected)==n
    before=keep_earliest_per_ticker(rows,market,10)
    rows[1]["made_up_forward_return"]=999.0
    rows[1]["made_up_quality_status"]="MATCHED"
    assert keep_earliest_per_ticker(rows,market,10)==before
    assert ("1101",market["1101"][0][0]["date"]) in before
    assert ("1101",market["1101"][0][11]["date"]) in before


def test_source_duplicate_signal_and_missing_ticker_day_fail_closed():
    rows,market=synthetic_events()
    rows[1]["event_day"]=rows[0]["event_day"]
    with pytest.raises(ValueError,match="875 source signals"):
        keep_earliest_per_ticker(rows,market,10)
    rows,market=synthetic_events()
    rows[5]["event_day"]="1900-01-01"
    with pytest.raises(ValueError,match="missing"):
        keep_earliest_per_ticker(rows,market,10)


def test_price_jump_diagnostic_not_automatically_a_corporate_action():
    prices=[
        dict(open="100",close="100"),
        dict(open="108",close="109"),
        dict(open="108",close="108"),
        dict(open="110",close="110"),
        dict(open="109",close="109"),
    ]
    assert maximum_path_discontinuity(prices,0,3)==pytest.approx(.09)
    assert maximum_path_discontinuity(prices,1,3)==pytest.approx(110/108-1)
    assert maximum_path_discontinuity(prices,2,3) is None
    prices[0]["close"]="0"
    with pytest.raises(ValueError,match="nonpositive"):
        maximum_path_discontinuity(prices,0,3)


def make_pair(group,code,day,delta,status="MATCHED"):
    return dict(group=group,stock_id=code,event_day=day,
        event_year=day[:4],matched_status=status,
        source_quality_pass=status=="MATCHED",
        matched_control_day="2020-02-01",
        max_absolute_overnight_or_close_jump_tplus1_to_tplus3=.085 if code=="1101" else .04,
        jump_diagnostic_8pct=code=="1101" if status=="MATCHED" else None,
        jump_diagnostic_10pct=False if status=="MATCHED" else None,
        **{"pair_difference_tplus"+str(h)+"_pp":delta if status=="MATCHED" else None
           for h in (1,3,5,10)},
        **{"keep_event_gap"+str(g):True for g in GAPS})


def test_sensitivity_counts_robustness_and_no_hiding_unmatched():
    a=make_pair("ALL_EVENTS","1101","2020-01-01",2.0)
    b=make_pair("ALL_EVENTS","1216","2021-01-01",-1.0)
    c=make_pair("ALL_EVENTS","1101","2020-01-02",None,"NOT_MATCHED")
    d=make_pair("prior_20d_breakout","1101","2020-01-01",2.0)
    rows=[a,b,c,d]
    selected={g:{(r["stock_id"],r["event_day"]) for r in (a,b,c)} for g in GAPS}
    selected[10].remove(("1101","2020-01-02"))
    result=summarize(rows,selected)
    original=result["0"]["ALL_EVENTS"]
    assert original["kept_group_signal_n"]==3
    assert original["matched_n"]==2
    assert original["no_matching_control_n"]==1
    assert original["path_gap_8pct_diagnostic_n"]==1
    assert original["path_gap_10pct_diagnostic_n"]==0
    assert original["3"]["mean_event_minus_control_pp"]==.5
    assert original["3"]["median_pair_difference_pp"]==.5
    assert original["3"]["ticker_year_cluster_count"]==2
    assert original["3"]["leave_one_ticker_year_min_pp"]==-1.0
    assert original["3"]["leave_one_ticker_year_max_pp"]==2.0
    assert result["10"]["ALL_EVENTS"]["repeats_excluded_n"]==1
    assert result["0"]["prior_20d_breakout"]["matched_n"]==1
    assert len(csv_body(rows).splitlines())==5


def test_source_and_all_profit_claims_immutably_locked():
    assert GAPS==(0,5,10,20)
    assert JUMP_DIAGNOSTIC==(0.08,0.10)
    assert all(len(v)==64 for v in PINNED.values())
    for k in ("volume_causal_effect_established","live_order_fill_and_pnl_verified",
              "corporate_actions_adjusted","issuer_day_ordinary_stock_identity_verified"):
        assert k in LOCKS

def test_previous_match_status_is_normalized_exactly_once():
    from research_backtest.eight_matched_cluster_price_continuity import normalize_matched_status
    for state in ("MATCHED","NOT_MATCHED","SOURCE_QUALITY_EXCLUDED",
                  "FORWARD_ACTION_OR_CENSOR"):
        assert normalize_matched_status({"match_status":state})=={"matched_status":state}
    with pytest.raises(ValueError,match="Unknown previous"):
        normalize_matched_status({"matched_status":"MATCHED"})
    with pytest.raises(ValueError,match="Unknown previous"):
        normalize_matched_status({"match_status":"UNVERIFIED_SUCCESS"})
