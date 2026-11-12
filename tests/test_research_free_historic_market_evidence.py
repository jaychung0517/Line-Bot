"""Synthetic-only tests: historical delisting+action+benchmarks source integrity."""
from __future__ import annotations
import datetime as dt
import json
import pytest
from research_backtest.free_historic_market_evidence import (
    PLAN,EIGHT,LOCKS,canon,inspect_rows,run
)
from research_backtest.free_historic_market_evidence_gate import replay


def fake_data(dataset, data_id, start, end):
    if dataset=="TaiwanStockDelisting":
        assert data_id is None and start is None and end is None
        return [
            {"date":"2013-02-01","stock_id":"3080","stock_name":"historical_expost_label"},
            {"date":"2016-08-31","stock_id":"4733","stock_name":"retrospective"},
            {"date":"2026-03-27","stock_id":"3454","stock_name":"outside_study_end"},
        ]
    if dataset=="TaiwanStockTotalReturnIndex":
        assert data_id in ("TAIEX","TPEx")
        day=dt.date(2003,1,1)
        return [{"date":str(day+dt.timedelta(days=i)),
                 "stock_id":data_id,"price":10000.0+i} for i in range(600)]
    if dataset=="TaiwanStockCapitalReductionReferencePrice":
        assert data_id in EIGHT
        return [{"date":"2022-01-03","stock_id":"1101",
                 "ClosingPriceonTheLastTradingDay":10,
                 "PostReductionReferencePrice":11}] if data_id=="1101" else []
    if dataset=="TaiwanStockSplitPrice":
        assert data_id is None and start is None
        return [{"date":"2025-06-18","stock_id":"0050",
                 "before_price":188.65,"after_price":47.16,"type":"分割"}]
    if dataset=="TaiwanStockParValueChange":
        return [{"date":"2022-01-01","stock_id":"8070",
                 "before_close":190,"after_ref_close":19}]
    raise ValueError("Unapproved data source")


def test_fixed_no_paid_bulks_and_historical_coverage():
    assert len(PLAN)==13
    assert PLAN[0]==("delisting_all","TaiwanStockDelisting",None,None,None)
    assert {x[2] for x in PLAN[1:3]}=={"TAIEX","TPEx"}
    assert len({x[2] for x in PLAN if x[1]=="TaiwanStockCapitalReductionReferencePrice"})==8
    assert all(x[1]!="TaiwanStockPriceAdj" for x in PLAN)
    assert "full_market_2006_2025_backtest_enabled" in LOCKS


def test_real_source_inventories_exclude_post_2025_delists(tmp_path):
    root=tmp_path/"source"
    report=run(root,fetch_fn=fake_data,sleep_fn=lambda _:None)
    assert report["summary"]["fixed_requests"]==13
    assert report["summary"]["datasets_response_ok"]==13
    assert report["summary"]["delisted_2006_2025_source_distinct_codes"]==2
    assert report["summary"]["delisted_2006_2025_source_rows"]==2
    assert report["summary"]["benchmarks_usable"] is True
    assert report["summary"]["reduction_8code_observations"]==1
    assert report["summary"]["global_split_source_rows"]==1
    assert report["summary"]["global_parvalue_source_rows"]==1
    assert report["complete_historic_twse_tpex_issuer_day_verified"] is False
    assert replay(root)["status"]=="STOP_REVIEW_REQUIRED"
    assert replay(root)["errors"]==[]


def test_source_hash_or_manifest_inflation_cannot_pass(tmp_path):
    root=tmp_path/"source"
    run(root,fetch_fn=fake_data,sleep_fn=lambda _:None)
    file=root/"private_provider_data"/"delisting_all.json"
    file.write_bytes(file.read_bytes()+b" ")
    gate=replay(root)
    assert gate["status"]=="STOP_ERROR"
    assert any("hash" in x.lower() for x in gate["errors"])


def test_no_provider_fetch_restriction_bypass_or_zero_imputation(tmp_path):
    def no_delist(dataset,code,start,end):
        if dataset=="TaiwanStockDelisting":
            raise RuntimeError("Provider HTTP 400: unavailable for this plan")
        return fake_data(dataset,code,start,end)
    root=tmp_path/"source"
    report=run(root,fetch_fn=no_delist,sleep_fn=lambda _:None)
    assert report["summary"]["delisted_source_status"]=="SOURCE_UNAVAILABLE_REVIEW"
    assert report["summary"]["delisted_2006_2025_source_distinct_codes"] is None
    assert "delisting_all" in report["summary"]["unavailable_keys"]
    assert replay(root)["status"]=="STOP_REVIEW_REQUIRED" # Index still observed
    assert not (root/"private_provider_data"/"delisting_all.json").exists()


def test_index_and_corporate_action_schema_fail_closed():
    with pytest.raises(ValueError,match="Duplicate benchmark"):
        inspect_rows(PLAN[1],[{"date":"2018-01-01","stock_id":"TAIEX","price":123},
                               {"date":"2018-01-01","stock_id":"TAIEX","price":456}])
    with pytest.raises(ValueError,match="Source id mismatch"):
        inspect_rows(PLAN[3],[{"date":"2018-01-01","stock_id":"1216"}])
    with pytest.raises(ValueError,match="Nonpositive"):
        inspect_rows(PLAN[2],[{"date":"2018-01-01","stock_id":"TPEx","price":0}])
    with pytest.raises(ValueError,match="bounded"):
        canon([1])


def test_no_empty_archived_source_becomes_false_success(tmp_path):
    root=tmp_path/"source"
    run(root,fetch_fn=lambda *args: [],sleep_fn=lambda _:None)
    result=replay(root)
    assert result["status"]=="STOP_ERROR"
    assert any("No useful" in s for s in result["errors"])
