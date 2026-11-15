"""No-HTTP 2021-2026 FinMind Free TAIEX candidate source checkpoint tests."""
import json
import zipfile
from datetime import date,timedelta
import pytest
from research_backtest import v13_finmind_free_taiex_2021_2026_resumable_collector as m

def make_calendar(tmp_path,monkeypatch):
    d=date(2021,9,1);end=date(2026,11,13);ds=[]
    while d<=end:
        if d.weekday()<5:ds.append(d.isoformat())
        d+=timedelta(days=1)
    raw=json.dumps({"msg":"success","status":200,
                    "data":[{"date":v} for v in ds]}).encode()
    monkeypatch.setattr(m,"CALENDAR_RAW_SHA",m.sha(raw))
    path=tmp_path/"original_calendar.zip"
    with zipfile.ZipFile(path,"w") as z:
        z.writestr("raw/01_trading_dates.json",raw)
    return path,ds

def get(day,token):
    close=43675.12 if day=="2026-11-13" else 21000.0
    return json.dumps({"status":200,"msg":"success","data":[
        {"date":day+" 09:00:00","TAIEX":close-20.0},
        {"date":day+" 13:30:00","TAIEX":close},
    ]}).encode()

def prior(tmp_path,out):
    p=tmp_path/"old_state.zip"
    with zipfile.ZipFile(p,"w") as z:
        z.write(out/"state/state.json",arcname="state.json")
    return p

def test_calendar_exact_provenance_and_date_window(tmp_path,monkeypatch):
    p,d=make_calendar(tmp_path,monkeypatch)
    rows=m.calendar_from_verified_zip(p)
    assert rows==d and len(rows)>1200
    monkeypatch.setattr(m,"CALENDAR_RAW_SHA","0"*64)
    with pytest.raises(ValueError,match="SHA"):
        m.calendar_from_verified_zip(p)

def test_five_year_pilot_then_restart_without_redownloading(tmp_path,monkeypatch):
    p,ds=make_calendar(tmp_path,monkeypatch)
    out=tmp_path/"pilot"
    qa=m.collect(p,None,out,"run-1",pilot=True,max_calls=5,getter=get,sleeper=lambda s:None)
    assert qa["pilot_verified"]
    assert qa["completed_candidate_days"]==5
    assert qa["all_official_spot_history_validated"] is False
    assert m.verify(out)["new_api_calls"]==5
    previous=prior(tmp_path,out)
    out2=tmp_path/"regular"
    done=m.collect(p,previous,out2,"run-2",max_calls=3,
                   getter=get,sleeper=lambda s:None)
    assert done["new_api_calls"]==3
    assert done["completed_candidate_days"]==8
    assert done["remaining_unrequested"]==len(ds)-8
    assert m.verify(out2)["completed_candidate_days"]==8
    originals={x.name for x in (out2/"batch/raw").iterdir()}
    assert all(d+".json" not in originals for d in m.PILOT_DATES)

def test_historic_bulk_cannot_start_before_successful_pilot(tmp_path,monkeypatch):
    p,ds=make_calendar(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match="pilot"):
        m.collect(p,None,tmp_path/"never","run",max_calls=1,getter=get)

def test_invalid_source_day_stops_records_review_not_fake_holiday(tmp_path,monkeypatch):
    p,ds=make_calendar(tmp_path,monkeypatch)
    def bad(day,token):
        return json.dumps({"status":200,"data":[
            {"date":day+" 13:29:55","TAIEX":20000}
        ]}).encode()
    out=tmp_path/"bad"
    a=m.collect(p,None,out,"run",pilot=True,max_calls=5,
                getter=bad,sleeper=lambda s:None)
    assert a["stop_reason"]=="SOURCE_REVIEW_REQUIRED_STOP_NO_RETRY"
    assert a["review_required_days"]==1
    assert a["completed_candidate_days"]==0
    assert not a["pilot_verified"]
    assert m.verify(out)["review_required_days"]==1

def test_provider_402_429_stop_without_retry_and_preserve_state(tmp_path,monkeypatch):
    p,d=make_calendar(tmp_path,monkeypatch)
    calls=[]
    def fail(day,token):
        calls.append(day)
        raise RuntimeError("HTTP 429 rate limit")
    out=tmp_path/"quota"
    a=m.collect(p,None,out,"run",pilot=True,max_calls=5,
                getter=fail,sleeper=lambda s:None)
    assert calls==[m.PILOT_DATES[0]]
    assert a["stop_reason"]=="PROVIDER_UNAVAILABLE_OR_QUOTA_STOP_NO_RETRY"
    assert a["completed_candidate_days"]==0
    assert m.verify(out)["new_api_calls"]==1

def test_state_namespace_rejects_old_2020_22_source_checkpoint(tmp_path,monkeypatch):
    p,d=make_calendar(tmp_path,monkeypatch)
    old=tmp_path/"wrong.zip"
    with zipfile.ZipFile(old,"w") as z:
        z.writestr("state.json",json.dumps({"schema":"P0_FINMIND_FREE_2020_2022_EXTENSION_PRIVATE_V1"}))
    with pytest.raises(ValueError):
        m.collect(p,old,tmp_path/"no","run",pilot=True,max_calls=5,getter=get)

def test_no_oversized_call_budget_or_overwrite_original(tmp_path,monkeypatch):
    p,d=make_calendar(tmp_path,monkeypatch)
    with pytest.raises(ValueError):
        m.collect(p,None,tmp_path/"never","run",pilot=True,max_calls=176,getter=get)
    taken=tmp_path/"already";taken.mkdir()
    with pytest.raises(ValueError):
        m.collect(p,None,taken,"run",pilot=True,max_calls=5,getter=get)
