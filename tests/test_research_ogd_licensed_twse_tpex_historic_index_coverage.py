"""Entirely OFFLINE OGD index-source tests; no automatic market requests."""
from __future__ import annotations
import json
from pathlib import Path
import pytest

from research_backtest import ogd_licensed_twse_tpex_historic_index_coverage as m

TWSE = ("日期,開盤指數,最高指數,最低指數,收盤指數\n"
        "2026/11/10,\"27,001.1\",\"27,300.1\",\"26,900.0\",\"27,240.8\"\n"
        "2026/11/11,\"27,240.8\",\"27,351.2\",\"27,200.2\",\"27,301.4\"\n").encode("utf-8")
TPEX = ("資料日期,開市,最高價,最低價,收市,漲跌\n"
        "115/11/10,300.0,302.0,299.0,301.5,2.5\n"
        "115/11/11,301.5,306.1,301.0,304.2,2.7\n").encode("utf-8")

def test_license_pages_and_resource_actions_are_exact_and_source_specific():
    assert [s["dataset_id"] for s in m.SOURCES]==["11755","11391"]
    assert m.SOURCES[0]["resource"]=="https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?response=open_data"
    assert m.SOURCES[1]["resource"]=="https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?response=data"
    assert all(s["dataset_page"].startswith("https://data.gov.tw/dataset/") for s in m.SOURCES)
    assert m.LICENSE_URL=="https://data.gov.tw/license"
    assert m.MAX_BYTES==2_000_000

def test_twse_gregorian_and_tpex_roc_original_sources_independently_parse():
    a=m.coverage(TWSE,m.SOURCES[0])
    b=m.coverage(TPEX,m.SOURCES[1])
    assert a["venue"]=="TWSE" and b["venue"]=="TPEX"
    assert a["raw_index_row_count"]==2 and b["raw_index_row_count"]==2
    assert a["first_observed_index_day"]==b["first_observed_index_day"]=="2026-11-10"
    assert a["last_observed_index_day"]==b["last_observed_index_day"]=="2026-11-11"
    assert a["all_20_historic_years_have_at_least_one_index_row"] is False
    assert a["all_2006_2025_open_sessions_and_nontrading_dates_proven"] is False

def test_gregorian_roc_dates_reject_ambiguous_and_impossible_calendar():
    assert m.date_str("2006-01-03")=="2006-01-03"
    assert m.date_str("95/01/03")=="2006-01-03"
    assert m.date_str("1151113")=="2026-11-13"
    assert m.date_str("20261113")=="2026-11-13"
    for s in ("115/02/30","bad","311/01/01","20269999",""):
        with pytest.raises(ValueError):m.date_str(s)

def test_real_20_years_cannot_be_claimed_complete_merely_from_one_per_year():
    csv_data="日期,收盤指數\n"+ "".join(
        f"{y}/01/05,1000\n" for y in range(2006,2026))
    x=m.coverage(csv_data.encode(),m.SOURCES[0])
    assert x["historic_years_2006_2025_with_at_least_one_index_row"]==20
    assert x["all_20_historic_years_have_at_least_one_index_row"] is True
    assert x["all_2006_2025_open_sessions_and_nontrading_dates_proven"] is False
    assert x["original_index_release_time_asof_historic_T_proven"] is False

def test_empty_html_non_utf8_or_invalid_source_headers_cannot_generate_dates():
    for raw in (b"",b"<html>denied</html>",b"\xff\xfe",
                b"Date,foo,bar\n2000/01/01,1,2\n"):
        with pytest.raises(ValueError):m.coverage(raw,m.SOURCES[0])

def test_wrong_index_price_duplicate_day_and_incomplete_row_fail_closed():
    for raw in (
        "日期,收盤指數\n115/01/01,0\n",
        "日期,收盤指數\n115/01/01,-4\n",
        "日期,收盤指數\n115/01/01,NaN\n",
        "日期,收盤指數\n115/01/01,22\n115/01/01,23\n",
        "日期,收盤指數\n115/01/01\n",
    ):
        with pytest.raises(ValueError):m.coverage(raw.encode(),m.SOURCES[0])

def test_supported_official_json_shape_is_only_parse_and_not_invent_sessions():
    j={"tables":[{"fields":["資料日期","收市"],
                  "data":[["115/11/10","300.1"],["115/11/11","302.1"]]}]}
    a=m.coverage(json.dumps(j,ensure_ascii=False).encode("utf8"),m.SOURCES[1])
    assert a["raw_index_row_count"]==2
    assert a["missing_dates_are_UNKNOWN_not_verified_CLOSED"] is True

def test_exact_two_source_http_200_and_sha_replay_without_further_network(tmp_path):
    calls=[]
    def getter(url):
        calls.append(url)
        return 200,TWSE if url==m.SOURCES[0]["resource"] else TPEX
    folder=tmp_path/"orig"
    manifest=m.build(folder,getter=getter,pause=lambda _:None,
                     acquired_utc="2026-11-13T00:00:00+00:00")
    assert calls==[s["resource"] for s in m.SOURCES]
    assert [x["coverage_state"] for x in manifest["per_source_coverage"]]==[
        "PARSED_ORIGINAL_INDEX_DATED_OBSERVATIONS_ONLY"]*2
    assert m.verify(folder)["status"]=="STOP_REVIEW_REQUIRED"
    assert len(calls)==2
    assert len(list(folder.glob("original_government_index_sources/*")))==2
    with pytest.raises(ValueError,match="overwrite"):
        m.build(folder,getter=getter)

def test_403_first_source_halts_second_source_without_retry(tmp_path):
    calls=[]
    def denied(url):
        calls.append(url);return 403,b""
    folder=tmp_path/"blocked"
    x=m.build(folder,getter=denied,pause=lambda _:None,
              acquired_utc="2026-11-13T00:00:00+00:00")
    assert calls==[m.SOURCES[0]["resource"]]
    assert x["per_source_coverage"][0]["coverage_state"]=="SOURCE_ACCESS_BLOCKED_STOP_NO_RETRY"
    assert x["per_source_coverage"][1]["coverage_state"]=="SKIPPED_AFTER_SOURCE_ACCESS_BLOCK"
    assert m.verify(folder)["status"]=="STOP_REVIEW_REQUIRED"

def test_second_source_http429_keeps_first_raw_and_stops_all_other_access(tmp_path):
    calls=[]
    def response(url):
        calls.append(url)
        return (200,TWSE) if url==m.SOURCES[0]["resource"] else (429,b"")
    folder=tmp_path/"mixed"
    x=m.build(folder,getter=response,pause=lambda _:None,
              acquired_utc="2026-11-13T00:00:00+00:00")
    assert len(calls)==2
    assert x["per_source_coverage"][0]["coverage_state"]=="PARSED_ORIGINAL_INDEX_DATED_OBSERVATIONS_ONLY"
    assert x["per_source_coverage"][1]["coverage_state"]=="SOURCE_ACCESS_BLOCKED_STOP_NO_RETRY"
    assert m.verify(folder)["status"]=="STOP_REVIEW_REQUIRED"

def test_report_mutated_source_SHA_is_detected(tmp_path):
    folder=tmp_path/"orig"
    m.build(folder,getter=lambda u:(200,TWSE if "twse" in u else TPEX),
            pause=lambda _:None,acquired_utc="2026-11-13T00:00:00+00:00")
    f=folder/m.SOURCES[1]["path"]
    f.write_bytes(f.read_bytes()+b"garbage")
    with pytest.raises(ValueError,match="SHA"):m.verify(folder)

def test_second_source_unparseable_format_archived_but_not_promoted_to_dates(tmp_path):
    folder=tmp_path/"orig"
    m.build(folder,getter=lambda u:(200,TWSE if "twse" in u else b"<html>bad</html>"),
            pause=lambda _:None,acquired_utc="2026-11-13T00:00:00+00:00")
    x=m.verify(folder)
    assert x["original_source_checks"]["TPEX"]["observed_years"]==[]
    assert x["original_source_checks"]["TPEX"]["state"]=="SOURCE_FORMAT_UNVERIFIED"
