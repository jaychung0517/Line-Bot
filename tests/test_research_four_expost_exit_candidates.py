"""Four ex-post terminated code collisions are source leads only."""
import csv,io
import pytest
from research_backtest.four_expost_exit_candidates import reconcile,encode,EXPECTED_ABSENT,BLOCK

def fixture_rows():
    old=[]
    for i in range(49):
        code=EXPECTED_ABSENT[i] if i<4 else str(5000+i)
        old.append({"code":code,"current_twse_code_found":"False" if i<4 else "True"})
    dates=["2007-12-24","2013-02-01","2026-03-27","2016-08-31"]
    events=[]
    for i,code in enumerate(EXPECTED_ABSENT):
        events.append({"stock_id":code,"company_name":"SourceName"+code,
          "delisted_date":dates[i],"security_type_verified":False,"known_at_event_time":False})
    return old,events

def test_four_distinct_expost_exit_event_years():
    old,terminated=fixture_rows()
    rows=reconcile(old,terminated)
    assert [r["code"] for r in rows]==list(EXPECTED_ABSENT)
    assert [r["expost_twse_termination_date"] for r in rows]==[
        "2007-12-24","2013-02-01","2026-03-27","2016-08-31"]
    assert sum(r["event_relative_to_2006_2025"]=="WITHIN_2006_2025" for r in rows)==3
    assert sum(r["event_relative_to_2006_2025"]=="AFTER_2025" for r in rows)==1
    assert all(r["company_registration_identity_on_termination_verified"] is False for r in rows)
    assert all(r["pit_verified"] is False for r in rows)
    assert len(list(csv.DictReader(io.StringIO(encode(rows).decode()))))==4

def test_missing_or_duplicate_official_exit_event_fails():
    old,terminations=fixture_rows()
    with pytest.raises(ValueError,match="absent"):
        reconcile(old,terminations[1:])
    with pytest.raises(ValueError,match="multiple"):
        reconcile(old,terminations+terminations[:1])

def test_source_type_and_pit_are_not_promotable():
    old,terminations=fixture_rows()
    terminations[0]["known_at_event_time"]=True
    with pytest.raises(ValueError,match="incorrectly treated"):
        reconcile(old,terminations)

def test_49_candidate_count_and_four_code_absence_pinned():
    old,terminations=fixture_rows()
    old[0]["current_twse_code_found"]="True"
    with pytest.raises(ValueError,match="exactly four"):
        reconcile(old,terminations)
    assert "full_market_backtest_enabled" in BLOCK
