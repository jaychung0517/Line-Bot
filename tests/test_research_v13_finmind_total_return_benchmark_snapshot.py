"""Synthetic no-HTTP checks of 2-call FinMind Free market TR source contract."""
import json
from pathlib import Path
import pytest
from research_backtest import v13_finmind_total_return_benchmark_snapshot as m

def fixture(venue,token=""):
    return json.dumps({"status":200,"data":[
        {"date":"2026-11-11","stock_id":m.VENUES[venue],"price":247.5},
        {"date":"2026-11-13","stock_id":m.VENUES[venue],"price":250.1}]}).encode()

def test_two_index_only_no_paid_price_history():
    assert m.DATASET=="TaiwanStockTotalReturnIndex"
    assert m.PERIOD==("2025-09-01","2026-11-13")
    with pytest.raises(ValueError):m.source_url("2330")

def test_private_source_SHA_replay_and_limit(tmp_path):
    folder=tmp_path/"one"
    r=m.produce(folder,"FAKE",downloader=fixture)
    assert len(r["sources"])==2
    assert m.verify(folder)["complete_both_venues"]
    assert m.verify(folder)["venues"]["TWSE"]["rows"]==2
    assert not r["market_index_asof_T_price_regime_claim_allowed"]

def test_altered_source_bytes_fail_without_new_request(tmp_path):
    folder=tmp_path/"one";m.produce(folder,downloader=fixture)
    p=folder/"original/TWSE_total_return_index_raw.json"
    p.write_bytes(p.read_bytes()+b" ")
    with pytest.raises(ValueError,match="SHA"):m.verify(folder)

def test_source_gates_dates_and_wrong_index_id():
    sample={"status":200,"data":[{"date":"2027-01-01","stock_id":"TAIEX","price":10.0}]}
    with pytest.raises(ValueError,match="outside"):
        m.validate(json.dumps(sample).encode(),"TWSE")
    sample["data"][0]["date"]="2026-11-13"
    sample["data"][0]["stock_id"]="TPEx"
    with pytest.raises(ValueError,match="Wrong provider"):
        m.validate(json.dumps(sample).encode(),"TWSE")

def test_provider_quota_stop_no_fake_market_data(tmp_path):
    calls=[]
    def blocked(venue,token=""):
        calls.append(venue)
        raise ValueError("HTTP429")
    out=tmp_path/"blocked";r=m.produce(out,downloader=blocked)
    assert calls==["TWSE"]
    assert r["sources"][0]["state"]=="SOURCE_FAILED_STOP_NO_RETRY"
    assert not m.verify(out)["complete_both_venues"]
