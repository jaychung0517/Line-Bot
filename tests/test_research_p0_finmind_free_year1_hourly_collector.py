"""Offline deterministic tests for source-only whole-market FinMind Free batches."""
import json
from pathlib import Path
import zipfile

import pytest
from research_backtest import p0_finmind_free_year1_hourly_collector as m


IDS=["1101","2330","3454","8069"]


def source(code="2330", day="2026-11-13", o=50, h=55, l=49, c=54, v=100000):
    return json.dumps({"status":200,"data":[{
        "date":day, "stock_id":code,"open":o,"max":h,"min":l,"close":c,
        "Trading_Volume":v,"Trading_money":5400000,
        "Trading_turnover":111
    }]},ensure_ascii=False).encode()


def fake_seeds(_a,_b):
    return IDS,{"source_original":"synthetic_unit_test_not_real"}


def state_zip(folder, dest):
    with zipfile.ZipFile(dest,"w",zipfile.ZIP_DEFLATED) as z:
        z.write(folder/"state.json","state.json")
    return dest


def test_candidate_ids_market_exits_and_nonfourdigit():
    info=[{"stock_id":"2330","type":"twse"},
          {"stock_id":"8069","type":"tpex"},
          {"stock_id":"8069","type":"emerging"},
          {"stock_id":"0050","type":"twse"},
          {"stock_id":"00631L","type":"twse"}]
    exits=[{"stock_id":"3454"},{"stock_id":"00842B"}]
    assert m.candidate_ids(info,exits)==["0050","2330","3454","8069"]
    assert m.new_state(IDS,{"seed":1})["first_formal_all_market_backtest_enabled"] is False


def test_valid_source_and_zero_ohlc_do_not_turn_missing_into_zero_profit():
    x=m.inspect("2330",source())
    assert x["year1_valid_source_bars"]==1
    assert x["unpriced_or_inconsistent_bars"]==0
    assert x["historic_ordinary_PIT_classification_verified"] is False
    y=m.inspect("2330",source(o=0))
    assert y["year1_valid_source_bars"]==0
    assert y["unpriced_or_inconsistent_bars"]==1


def test_quota_and_bad_code_and_wrong_id_fail_closed():
    with pytest.raises(m.QuotaStop):
        m.inspect("2330",b'{"status":402,"data":[]}')
    with pytest.raises(ValueError,match="Wrong stock ID"):
        m.inspect("2317",source("2330"))
    with pytest.raises(ValueError,match="Unapproved"):
        m.make_url("00631L")
    with pytest.raises(ValueError,match="Out-of-range"):
        m.inspect("2330",source(day="2027-11-13"))


def test_first_batch_2_of_4_and_two_independent_replays(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"seeds",fake_seeds)
    output=tmp_path/"first"
    calls=[]
    def downloader(code,token):
        calls.append((code,bool(token)))
        return source(code)
    t=[2000000000.0]
    def clock():
        t[0]+=1.5
        return t[0]
    r=m.collect(tmp_path/"seed1",tmp_path/"seed2",None,output,
                "43440000000","SECRET_NEVER_PERSIST",max_calls=2,
                downloader=downloader,sleeper=lambda _:None,clock=clock)
    assert [c for c,_ in calls]==IDS[:2]
    assert r["authenticated_token_present"] is True
    assert r["cumulative_stock_codes_with_source_response"]==2
    assert r["pending_codes"]==2
    assert m.verify_batch(output/"batch")["verified_new_codes"]==2
    assert m.verify_checkpoint(output/"state")["pending_source_responses"]==2
    assert b"SECRET_NEVER_PERSIST" not in (output/"state"/"state.json").read_bytes()


def test_resume_from_exact_checkpoint_skips_old_codes(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"seeds",fake_seeds)
    t=[2000000000.0]
    def clock():
        t[0]+=1.5
        return t[0]
    a=tmp_path/"a"
    m.collect(tmp_path/"i",tmp_path/"o",None,a,"43440000000","",
              max_calls=2,downloader=lambda code,token:source(code),
              sleeper=lambda _:None,clock=clock)
    z=state_zip(a/"state",tmp_path/"state.zip")
    t[0]+=3601
    calls=[]
    def fetch(code,token):
        calls.append(code)
        return source(code)
    b=tmp_path/"b"
    r=m.collect(tmp_path/"i",tmp_path/"o",z,b,"43440000001","",
                max_calls=2,downloader=fetch,sleeper=lambda _:None,clock=clock)
    assert calls==IDS[2:]
    assert r["pending_codes"]==0
    assert r["download_complete_for_candidates"] is True
    assert m.verify_checkpoint(b/"state")["completed_source_responses"]==4


def test_rolling_hour_budget_avoids_two_consecutive_runs_double_spending(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"seeds",fake_seeds)
    t=[2000000000.0]
    def clock():
        t[0]+=1.5
        return t[0]
    a=tmp_path/"one"
    m.collect(tmp_path/"i",tmp_path/"o",None,a,"43440000000","",
              max_calls=2,downloader=lambda c,t:source(c),
              sleeper=lambda _:None,clock=clock)
    z=state_zip(a/"state",tmp_path/"first.zip")
    b=tmp_path/"two"
    r=m.collect(tmp_path/"i",tmp_path/"o",z,b,"43440000001","",
                max_calls=2,downloader=lambda c,t:source(c),
                sleeper=lambda _:None,clock=clock)
    assert r["actual_request_attempts_this_run"]==0
    assert r["provider_stop_reason"]=="ROLLING_3600_SECOND_BUDGET_REACHED"


def test_quota_immediate_stop_keeps_all_codes_pending(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"seeds",fake_seeds)
    def downloader(_code,_token):
        raise m.QuotaStop("402")
    r=m.collect(tmp_path/"i",tmp_path/"o",None,tmp_path/"q",
                "43440000000","",downloader=downloader,
                sleeper=lambda _:None,clock=lambda:2000000000.)
    assert r["actual_request_attempts_this_run"]==1
    assert r["pending_codes"]==4
    assert r["provider_stop_reason"]=="PROVIDER_QUOTA_402_OR_429_STOP"


def test_raw_tamper_rejected_and_bad_checkpoint_rejected(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"seeds",fake_seeds)
    out=tmp_path/"sample"
    m.collect(tmp_path/"i",tmp_path/"o",None,out,"43440000000","",
              max_calls=1,downloader=lambda code,token:source(code),
              sleeper=lambda _:None,clock=lambda:2000000000.)
    p=out/"batch"/"raw"/"1101.json"
    p.write_bytes(p.read_bytes()+b" ")
    with pytest.raises(ValueError,match="Tampered"):
        m.verify_batch(out/"batch")
    bad=m.new_state(IDS,{"source_original":"synthetic_unit_test_not_real"})
    bad["quality_gate"]="PASSED_ISSUER_PIT"
    with zipfile.ZipFile(tmp_path/"bad.zip","w") as z:
        z.writestr("state.json",m.canonical(bad))
    with pytest.raises(ValueError,match="Prior state"):
        m.restore_state(tmp_path/"bad.zip",IDS,fake_seeds(None,None)[1])
