"""Unit tests are 100% offline: source grant does not prove 20-year sessions."""
import json
from datetime import date
from pathlib import Path
import pytest

from research_backtest import ogd11761_one_resource_calendar_license_probe as m

REAL_PAGE="https://data.gov.tw/dataset/11761"

def example():
    return ("Name,Date,Weekday,Description\n"
            "中華民國開國紀念日,1150101,四,依規定放假1日。\n"
            "國曆新年開始交易日,1150102,五,新年開始交易\n"
            "市場無交易，僅辦理結算交割作業,1150212,四,\n"
            "農曆春節前最後交易日,1150211,三,交易日\n").encode("utf-8")

def test_parser_licensed_schedule_is_NOT_complete_market_session_calendar():
    x=m.interpret(example())
    assert x["calendar_years"]==[2026]
    assert x["original_CSV_rows"]==4
    assert x["notice_categories"]["EXPLICIT_MARKET_NO_TRADING_ANNOUNCEMENT"]==1
    assert x["notice_categories"]["EXPLICIT_TRADING_START_ANNOUNCEMENT"]==1
    assert x["source_has_complete_2006_2025_TWSE_trading_sessions"] is False
    assert x["source_has_complete_2006_2025_TPEX_trading_sessions"] is False

def test_original_government_resource_license_grant_is_source_specific():
    assert m.DATASET_PAGE==REAL_PAGE
    assert m.LICENSE_PAGE=="https://data.gov.tw/license"
    assert m.SOURCE_URL=="https://www.twse.com.tw/holidaySchedule/holidaySchedule?response=open_data"
    assert m.MAX_BYTES==150000

def test_chinese_original_header_and_bom_are_supported():
    raw="\ufeff名稱,日期,星期,說明\n農曆春節前最後交易日,1150211,三,結束\n".encode("utf-8")
    x=m.interpret(raw)
    assert x["original_CSV_rows"]==1
    assert x["observed_date_min"]=="2026-02-11"

def test_roc_dates_cannot_be_guessed_from_english_gregorian_or_invalid():
    assert m._date("1150101")=="2026-01-01"
    assert m._date("115/02/12")=="2026-02-12"
    with pytest.raises(ValueError):
        m._date("2026-01-01")
    with pytest.raises(ValueError):
        m._date("1150230")
    with pytest.raises(ValueError):
        m._date("???")

def test_empty_html_or_ambiguous_schema_fails_closed():
    with pytest.raises(ValueError,match="missing or changed"):
        m.interpret("not,a,holiday,file\n".encode())
    with pytest.raises(ValueError,match="HTML"):
        m.interpret(b"<html><head><title>Error</title></head></html>")
    with pytest.raises(ValueError):
        m.interpret(b"")
    with pytest.raises(ValueError,match="Duplicate"):
        m.interpret(example()+b"XX,1150101,Fri,Duplicate\n")

def test_one_bounded_public_resource_then_independent_offline_verify(tmp_path):
    calls=[]
    def getter(url):
        calls.append(url)
        return (200,example())
    out=tmp_path/"source"
    x=m.create(out,getter=getter,fetched_utc="2026-11-12T22:55:00+00:00")
    assert calls==[m.SOURCE_URL]
    assert x["request_count"]==1
    assert x["audit"]["calendar_years"]==[2026]
    assert x["marketwide_historic_2006_2025_quality_ACCEPTED"] is False
    assert m.verify(out)["original_public_csv_SHA256_verified"]
    assert len(calls)==1  # independent verifier MUST NOT make network requests
    assert json.loads((out/"quality_gate.json").read_bytes())["status"]=="STOP_REVIEW_REQUIRED"
    with pytest.raises(ValueError,match="overwrite"):
        m.create(out,getter=getter)
    assert len(calls)==1

def test_one_bad_original_response_and_403_never_retries(tmp_path):
    calls=[]
    def reject(url):
        calls.append(url)
        return 403,b""
    out=tmp_path/"blocked"
    with pytest.raises(ValueError,match="403/429"):
        m.create(out,getter=reject)
    assert calls==[m.SOURCE_URL]
    state=json.loads((out/"source_error.json").read_bytes())
    assert state["attempts"]==1
    assert state["no_unlicensed_retry"] is True
    assert state["status"]=="STOP_ERROR"

def test_sha_and_license_scope_tampering_in_second_job_is_blocked(tmp_path):
    out=tmp_path/"audit"
    m.create(out,getter=lambda u:(200,example()),
             fetched_utc="2026-11-12T22:55:00+00:00")
    f=out/m.ORIGINAL
    f.write_bytes(f.read_bytes()+b"tampered")
    with pytest.raises(ValueError,match="SHA|bytes|classification"):
        m.verify(out)

def test_wrong_csv_column_or_date_cannot_be_silently_inferred():
    with pytest.raises(ValueError,match="schema"):
        m.interpret(b"Date,Date,Name,Description\n1150101,1150101,A,A\n")
    with pytest.raises(ValueError,match="ROC"):
        m.interpret(b"Name,Date,Weekday,Description\nA,20080101,Mon,X\n")

def test_source_only_notice_cannot_certify_all_future_open_or_exit_sessions():
    x=m.interpret(example())
    assert x["only_announcement_rows_not_all_venue_trading_sessions"] is True
    assert x["publication_at_historical_T_close_verified"] is False
    assert x["quote_open_or_execution_fill_verified"] is False
