"""2020-22 Free extension is source-only, idempotent and never rewrites year1."""
import json
from pathlib import Path
import zipfile
import pytest
from research_backtest import p0_finmind_free_historical_extension_2020_2022 as ex
from research_backtest import p0_finmind_free_year1_hourly_collector as base

CODES=["1101","2330","2603"]


def source(code,day="2021-08-30"):
    return json.dumps({"status":200,"data":[{
      "stock_id":code,"date":day,"open":20,"max":21,"min":19,"close":20.5,
      "Trading_Volume":100000,"Trading_money":2000000
    }]}).encode()


def fake_seeds(_a,_b):
    return CODES,{"provider_fixture":"synthetic_not_real"}


def clock(now):
    return lambda:now


def test_new_extension_window_distinct_schema_and_no_2023_overlap():
    assert ex.WINDOW_START=="2020-01-01"
    assert ex.WINDOW_END=="2022-12-31"
    assert ex.WINDOW_END < base.START
    assert ex.HIST_SCHEMA != base.SCHEMA


def test_actual_source_from_2021_and_all_codes_resume(monkeypatch,tmp_path):
    monkeypatch.setattr(base,"seeds",fake_seeds)
    original=(base.SCHEMA,base.START,base.YEAR1_START,base.END)
    a=tmp_path/"first"
    x=ex.collect(tmp_path/"info",tmp_path/"delist",a,"43590000001",
            token="FAKE",max_calls=2,downloader=lambda c,t:source(c),
            sleeper=lambda _:None,clock=clock(2000000000.))
    assert x["new_stock_source_files_sha_replayed"]==2
    assert x["pending_codes"]==1
    assert ex.verify(a)["source_sha_verified"]
    assert (base.SCHEMA,base.START,base.YEAR1_START,base.END)==original
    with zipfile.ZipFile(tmp_path/"state.zip","w") as z:
        z.write(a/"state"/"state.json","state.json")
    b=tmp_path/"second"
    y=ex.collect(tmp_path/"i",tmp_path/"o",b,"43590000002",
            previous_state_zip=tmp_path/"state.zip",token="FAKE",
            max_calls=2,downloader=lambda c,t:source(c),
            sleeper=lambda _:None,clock=clock(2000003700.))
    assert y["new_stock_source_files_sha_replayed"]==1
    assert y["pending_codes"]==0
    assert ex.verify(b)["state"]["completed_source_responses"]==3


def test_wrong_original_year1_state_never_accidentally_resumed(tmp_path):
    with zipfile.ZipFile(tmp_path/"bad.zip","w") as z:
        z.writestr("state.json",json.dumps({
          "schema":"P0_FINMIND_FREE_YEAR1_FULL_MARKET_CANDIDATES_BATCH_STATE_V1",
          "requested_start":"2023-01-01","requested_end":"2026-11-13"}))
    with pytest.raises(ValueError,match="Wrong historic window"):
        ex.check_download_inputs(tmp_path/"bad.zip")


def test_empty_2020_source_returns_unknown_not_fake_price(monkeypatch,tmp_path):
    monkeypatch.setattr(base,"seeds",fake_seeds)
    result=ex.collect(tmp_path/"i",tmp_path/"o",tmp_path/"empty","43590000003",
        token="",max_calls=1,
        downloader=lambda c,t:b'{"status":200,"data":[]}',
        sleeper=lambda _:None,clock=clock(2000000000.))
    assert result["new_stock_original_price_rows"]==0
    assert result["new_stock_source_files_sha_replayed"]==1
    assert result["formal_dynamic_R_research_not_computed"] is True


def test_source_2025_is_invalid_in_old_window(monkeypatch,tmp_path):
    monkeypatch.setattr(base,"seeds",fake_seeds)
    result=ex.collect(tmp_path/"i",tmp_path/"o",tmp_path/"err","43590000004",
       token="",max_calls=1,
       downloader=lambda c,t:source(c,"2025-01-01"),
       sleeper=lambda _:None,clock=clock(2000000000.))
    assert result["new_stock_source_files_sha_replayed"]==0
    assert result["provider_stop_reason"]=="SOURCE_SCHEMA_OR_INTEGRITY_EXCEPTION_REQUIRES_REVIEW"
