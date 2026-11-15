"""Offline TAIEX spot daily-source checkpoint QA; never confuse coverage with official certification."""
import json
import zipfile
from datetime import date,timedelta
import pytest
from research_backtest import v13_finmind_free_taiex_2021_2026_resumable_collector as c
from research_backtest import v13_taiex_spot_source_yearly_coverage as m


def source_files(tmp_path,monkeypatch):
    d=date(2021,9,1); stop=date(2026,11,13); dates=[]
    while d<=stop:
        if d.weekday()<5:
            dates.append(d.isoformat())
        d+=timedelta(days=1)
    raw=json.dumps({"status":200,"data":[{"date":x} for x in dates]}).encode()
    marker=c.sha(raw)
    monkeypatch.setattr(c,"CALENDAR_RAW_SHA",marker)
    monkeypatch.setattr(m,"CALENDAR_RAW_SHA",marker)
    cal=tmp_path/"calendar.zip"
    with zipfile.ZipFile(cal,"w") as z:
        z.writestr("raw/01_trading_dates.json",raw)
    state=c.new_state(dates)
    state["pilot_verified"]=True
    return cal,state,dates


def candidate(day,run_id="12345",price=12345.67):
    return {"source_day":day, "source_archive_run_id":run_id,
            "original_raw_sha256":"a"*64,
            "row_count":3241,
            "first_observed_timestamp":day+" 09:00:00",
            "last_observed_timestamp":day+" 13:30:00",
            "official_133000_close_candidate":price}


def test_known_source_rows_count_and_why_not_official(tmp_path,monkeypatch):
    cal,state,dates=source_files(tmp_path,monkeypatch)
    for d in dates[:5]:
        state["completed"][d]=candidate(d)
    p=tmp_path/"state.json"
    p.write_text(json.dumps(state))
    rows,a=m.audit_checkpoint(cal,p)
    assert len(rows)==5
    assert a["expected_vendor_sessions"]==len(dates)
    assert a["candidate_days"]==5
    assert a["remaining_unrequested_days"]==len(dates)-5
    assert a["full_TWSE_official_spot_close_crosschecked"] is False
    assert a["ready_to_run_M0_M3_market_filter_performance"] is False
    assert rows[0]["data_evidence_state"]==m.STATE_LABEL
    r=m.write_report(cal,p,tmp_path/"reports")
    assert r["derived_candidate_csv_sha256"]
    assert (tmp_path/"reports/taiex_spot_source_yearly_coverage_QA.json").exists()


def test_realistic_545_days_with_pilot_sentinels_and_year_counts(tmp_path,monkeypatch):
    cal,state,dates=source_files(tmp_path,monkeypatch)
    main=[d for d in dates if d.startswith(("2021","2022"))]
    year23=[d for d in dates if d.startswith("2023")]
    chosen=main+year23[:212]+["2024-01-02","2025-01-02","2026-11-13"]
    for day in chosen:
        state["completed"][day]=candidate(day)
    p=tmp_path/"source.zip"
    with zipfile.ZipFile(p,"w") as z:
        z.writestr("state.json",json.dumps(state))
    rows,result=m.audit_checkpoint(cal,p)
    assert len(rows)==len(chosen)
    assert result["per_year"][0]["raw_1330_candidate_days"]==len(
        [d for d in dates if d.startswith("2021")])
    assert result["per_year"][1]["raw_1330_candidate_days"]==len(
        [d for d in dates if d.startswith("2022")])
    assert result["per_year"][2]["raw_1330_candidate_days"]==212
    assert result["per_year"][3]["raw_1330_candidate_days"]==1
    assert result["per_year"][4]["raw_1330_candidate_days"]==1
    assert result["per_year"][5]["raw_1330_candidate_days"]==1


def test_failed_source_day_kept_review_never_missing_zero(tmp_path,monkeypatch):
    cal,state,dates=source_files(tmp_path,monkeypatch)
    state["completed"][dates[0]]=candidate(dates[0])
    state["review_required"][dates[1]]={"error_type":"ValueError"}
    p=tmp_path/"s.json"
    p.write_text(json.dumps(state))
    _,result=m.audit_checkpoint(cal,p)
    assert result["review_required_days"]==1
    assert result["remaining_unrequested_days"]==len(dates)-2
    assert result["candidate_days"]==1


def test_reject_corrupt_checkpoint_or_candidate_not_1330(tmp_path,monkeypatch):
    cal,state,dates=source_files(tmp_path,monkeypatch)
    state["completed"][dates[0]]=candidate(dates[0])
    state["completed"][dates[0]]["last_observed_timestamp"]=dates[0]+" 13:29:55"
    p=tmp_path/"s.json"
    p.write_text(json.dumps(state))
    with pytest.raises(ValueError,match="13:30"):
        m.audit_checkpoint(cal,p)
    state["completed"][dates[0]]=candidate(dates[0])
    state["completed"][dates[0]]["original_raw_sha256"]="bad"
    p.write_text(json.dumps(state))
    with pytest.raises(ValueError):
        m.audit_checkpoint(cal,p)
    state["completed"][dates[0]]=candidate(dates[0])
    state["calendar_date_count"]=0
    p.write_text(json.dumps(state))
    with pytest.raises(ValueError):
        m.audit_checkpoint(cal,p)
