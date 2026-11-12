"""Synthetic-only frozen diversified source QA: no actual FinMind HTTP."""
import datetime as dt
import json
from pathlib import Path
import pytest
from research_backtest.diverse_issuer_real_source_inventory import PLAN, MIN_WARMUP, RESEARCH_LOCKS, run
from research_backtest.diverse_issuer_source_gate import replay

def provider(dataset,code,start,end,token):
    assert not token
    assert any(item[0]==code and item[2]==start and item[3]==end for item in PLAN)
    if dataset=="TaiwanStockDividendResult":return []
    if code!="1101":return []
    start_date=dt.date(2017,1,1)
    result=[]
    for i in range(1350):
        result.append(dict(date=(start_date+dt.timedelta(days=i)).isoformat(),
                           stock_id=code,open=10,max=10.5,min=9.5,close=10.2,
                           Trading_Volume=3000000 if i==1200 else 1000000,
                           Trading_money=10000000))
    return result

def test_original_preselected_sectors_and_historical_exit_windows():
    assert len(PLAN)==8 and len({x[0] for x in PLAN})==8
    assert ("3454","TWSE_expost_exit_2026","2017-01-01",
            "2025-12-31","2020-01-01","2026-03-27") in PLAN
    for code,cohort,start,end,evaluate,delist in PLAN:
        assert start<=evaluate<=end
        if delist:assert end<delist
    assert MIN_WARMUP==500
    assert "full_2006_2025_market_backtest_enabled" in RESEARCH_LOCKS

def test_original_source_replay_and_no_missing_code_false_negative(tmp_path):
    out=tmp_path/"original"
    m=run(out,fetch_fn=provider,sleep_fn=lambda _:None)
    assert m["summary"]["plans"]==8
    assert m["summary"]["usable_bars_observed"]==1350
    assert m["summary"]["events_observed"]==1
    assert m["summary"]["codes_with_500_prior_bars"]==1
    assert m["summary"]["retrospective_exit_leads_with_usable_bars"]==0
    assert "3454" in m["summary"]["source_missing_or_error_codes"]
    assert m["full_2006_2025_market_backtest_enabled"] is False
    assert m["quality"][0]["event_count"]==1
    assert all(x["issuer_identity_on_historical_day_verified"] is False for x in m["quality"])
    q=replay(out)
    assert q["status"]=="STOP_REVIEW_REQUIRED" and q["errors"]==[]

def test_original_provider_json_mutation_cannot_pass(tmp_path):
    root=tmp_path/"original"
    run(root,fetch_fn=provider,sleep_fn=lambda _:None)
    raw=root/"original_provider"/"1101_price.json"
    raw.write_bytes(raw.read_bytes()+b" ")
    q=replay(root)
    assert q["status"]=="STOP_ERROR"
    assert any("SHA256" in x for x in q["errors"])

def test_derived_events_changed_independent_replay_fails(tmp_path):
    root=tmp_path/"original"
    run(root,fetch_fn=provider,sleep_fn=lambda _:None)
    derived=root/"derived_events"/"1101.csv"
    derived.write_bytes(derived.read_bytes()+b"forged")
    assert replay(root)["status"]=="STOP_ERROR"

def test_ended_ticker_observation_out_of_requested_window_is_never_used(tmp_path):
    def out_of_range(dataset,code,start,end,token):
        if dataset!="TaiwanStockPrice" or code!="3080":return []
        return [dict(date="2013-02-02",stock_id=code,
                     open=10,max=11,min=9,close=10.5,
                     Trading_Volume=1000000,Trading_money=10000000)]
    root=tmp_path/"original"
    m=run(root,fetch_fn=out_of_range,sleep_fn=lambda _:None)
    bad=next(x for x in m["quality"] if x["code"]=="3080")
    assert bad["status"]=="SOURCE_ERROR_REVIEW"
    assert "out-of-request" in bad["error_message"]
    assert replay(root)["status"]=="STOP_ERROR"

def test_all_empty_are_not_invented_historical_stock_absence(tmp_path):
    root=tmp_path/"original"
    m=run(root,fetch_fn=lambda *_:[],sleep_fn=lambda _:None)
    assert len(m["summary"]["source_missing_or_error_codes"])==8
    q=replay(root)
    assert q["status"]=="STOP_ERROR"
    assert any("No usable" in x for x in q["errors"])
