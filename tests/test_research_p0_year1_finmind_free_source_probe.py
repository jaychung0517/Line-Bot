"""Pure offline regressions; no provider API or user token access."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest

from research_backtest import p0_year1_finmind_free_source_probe as m

def row_for(spec, *, day="2026-11-12"):
    key, dataset, code, start, end = spec
    if dataset == "TaiwanStockInfo":
        return {"date": day, "stock_id": "8069", "stock_name": "TEST_OTC", "type": "tpex"}
    if dataset == "TaiwanStockTradingDate":
        return {"date": day}
    if dataset == "TaiwanStockDelisting":
        return {"date": "2026-03-27", "stock_id": "3454", "stock_name": "TEST_DELISTED"}
    return {
        "date": day, "stock_id": code, "Trading_Volume": 100000,
        "Trading_money": 5500000, "open": 50, "max": 57, "min": 48,
        "close": 55, "spread": 5, "Trading_turnover": 123,
    }

def payload(spec, rows=None, status=200):
    return json.dumps({"status":status, "data": rows if rows is not None else [row_for(spec)]},
                      ensure_ascii=False).encode("utf-8")

def test_plan_is_exact_six_free_requests_with_date_guard():
    assert len(m.PLAN) == 6
    assert len([x for x in m.PLAN if x[1] == "TaiwanStockPrice"]) == 3
    assert len([x for x in m.PLAN if x[2] is None]) == 3
    assert "data_id=2330" in m.query(m.PLAN[3])
    assert "data_id=" not in m.query(m.PLAN[0])
    assert "start_date=2023-01-01" in m.query(m.PLAN[5])
    with pytest.raises(ValueError, match="Unapproved"):
        m.query(("fake", "TaiwanStockPrice", None, "2023-01-01", "2026-11-13"))

def test_global_stock_type_is_not_historical_pit_membership():
    result=m.inspect(m.PLAN[0],payload(m.PLAN[0],[
        row_for(m.PLAN[0]),
        {"date":"2023-02-01","stock_id":"8069","stock_name":"TEST_EMERGING","type":"emerging"},
    ]))
    assert result["records"] == 2
    assert result["unique_codes"] == 1
    assert result["observed_source_market_types"] == ["emerging","tpex"]
    assert result["historical_ordinary_share_PIT_completeness_verified"] is False

def test_price_original_schema_but_not_marketwide_claim():
    r=m.inspect(m.PLAN[4],payload(m.PLAN[4]))
    assert r["records"] == 1
    assert r["dates_in_year1_event_window"] == 1
    assert r["zero_price_or_zero_volume_days_QA_only"] == 0
    assert r["historical_ordinary_share_PIT_completeness_verified"] is False

def test_failed_status_and_out_of_window_dates_fail_closed():
    with pytest.raises(ValueError,match="non-200"):
        m.inspect(m.PLAN[4], payload(m.PLAN[4],status=402))
    row = row_for(m.PLAN[4],day="2022-01-01")
    with pytest.raises(ValueError,match="out-of-request"):
        m.inspect(m.PLAN[4],payload(m.PLAN[4],[row]))

def test_bad_price_and_duplicate_day_rejected():
    row=row_for(m.PLAN[3])
    row["max"]=45
    with pytest.raises(ValueError,match="Inconsistent OHLC"):
        m.inspect(m.PLAN[3],payload(m.PLAN[3],[row]))
    row=row_for(m.PLAN[3])
    with pytest.raises(ValueError,match="Duplicate date"):
        m.inspect(m.PLAN[3],payload(m.PLAN[3],[row,row]))

def test_synthetic_six_source_collection_and_verified_replay(tmp_path):
    folder=tmp_path/"data"
    report=m.collect(folder,downloader=lambda x:payload(x),sleeper=lambda _:None)
    assert report["valid_source_count"] == 6
    assert report["quality_gate"] == "STOP_REVIEW_REQUIRED"
    r=m.verify(folder)
    assert r["verified_source_count"] == 6
    assert r["full_market_year1_verified"] is False
    with pytest.raises(FileExistsError):
        m.collect(folder,downloader=lambda x:payload(x),sleeper=lambda _:None)

def test_one_provider_failure_is_explicit_not_zero_and_sha_tamper_rejected(tmp_path):
    folder=tmp_path/"partial"
    def downloader(spec):
        if spec[0]=="trading_dates":
            raise ValueError("HTTP 429")
        return payload(spec)
    report=m.collect(folder,downloader=downloader,sleeper=lambda _:None)
    assert report["valid_source_count"] == 5
    assert report["dataset_results"][1]["state"]=="SOURCE_FAILED_REVIEW_REQUIRED"
    assert m.verify(folder)["verified_source_count"]==5
    blob=folder/"raw/00_stock_info.json"
    blob.write_bytes(blob.read_bytes()+b" ")
    with pytest.raises(ValueError,match="SHA"):
        m.verify(folder)

def test_null_issuer_dates_are_kept_unknown_without_fake_listing_dates():
    rows=[
        {"date":None,"stock_id":"8069","stock_name":"TEST_OLD","type":"tpex"},
        {"date":"2026-11-13","stock_id":"2330","stock_name":"TEST_LISTED","type":"twse"},
    ]
    r=m.inspect(m.PLAN[0],payload(m.PLAN[0],rows))
    assert r["records"]==2
    assert r["stock_info_undated_rows_unsafe_for_PIT"]==1
    assert r["source_first_date"]=="2026-11-13"
    assert r["historical_ordinary_share_PIT_completeness_verified"] is False

def test_targeted_one_source_repair_never_downloads_other_five(tmp_path):
    calls=[]
    def source(spec):
        calls.append(spec[0])
        return payload(spec,[{"date":None,"stock_id":"8080","stock_name":"TEST","type":"tpex"}])
    d=m.collect(tmp_path/"only",downloader=source,sleeper=lambda _:None,only_info=True)
    assert calls==["stock_info"]
    assert d["valid_source_count"]==1
    assert all(x["state"]=="SOURCE_NOT_REQUESTED_IN_THIS_SINGLE_SOURCE_REPAIR"
               for x in d["dataset_results"][1:])
    assert m.verify(tmp_path/"only")["verified_source_count"]==1
