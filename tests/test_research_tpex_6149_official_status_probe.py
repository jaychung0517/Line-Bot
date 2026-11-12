"""Synthetic source boundary tests; absolutely no TPEx network in pytest."""
import json
from pathlib import Path
import pytest
from research_backtest.tpex_6149_official_status_probe import (
    SOURCE_PAGE, BUDGET, MONTHS, DAYS, endpoint, official_action,
    summarize,collect,verify,canon
)

def fake_html():
    return b'<script>tables.init({ pattern: API_PATTERN, action: "afterTrading/altered", other: 1 });</script>'

def fake_json(code="6149"):
    return canon({"stat":"ok","tables":[{"title":"Suspended historical status",
        "data":[["97/09/10",code]],"fields":[{"name":"date"},{"name":"code"}]}]})

def test_only_registered_requests():
    assert endpoint("page")==SOURCE_PAGE
    assert "code=6149" in endpoint("month","2008/09/01")
    with pytest.raises(ValueError):endpoint("month","2026/11/01")
    with pytest.raises(ValueError):endpoint("status","2008/09/13","afterTrading/altered")
    with pytest.raises(ValueError):endpoint("status","2008/09/10","https://evil/")
    with pytest.raises(ValueError):endpoint("foobar")

def test_unverified_html_action_denied():
    assert official_action(fake_html())=="afterTrading/altered"
    assert official_action(b'<script>tables.init({action:"evil/collect"})</script>') is None
    assert official_action(b'<script>this page has no configured table</script>') is None

def test_no_rows_means_uncertain_not_tradable():
    assert summarize(fake_json())["state"]=="FOUND_6149"
    assert summarize(fake_json("9999"))["state"]=="NO_6149_ROW_UNCONFIRMED"
    assert summarize(b'<html>not json</html>')["state"]=="NON_JSON_UNCONFIRMED"

def test_exact_13_request_budget_immutable_and_original_replay(tmp_path):
    seen=[]
    def getter(u):
        seen.append(u)
        if u==SOURCE_PAGE:return 200,fake_html()
        return 200,fake_json()
    root=tmp_path/"research"
    m=collect(root,getter=getter,sleep=lambda n:None)
    assert m["requested"]==BUDGET==13
    assert len(seen)==13
    assert m["discovered_actual_status_action"]=="afterTrading/altered"
    assert m["observed_6149_status_rows"]==len(DAYS)
    assert verify(root)["official_response_bytes_replayed"]
    original=root/m["originals"][1]["source"]
    original.write_bytes(b"corrupted")
    assert verify(root)["status"]=="STOP_ERROR"

def test_403_429_stop_all_not_bypassed(tmp_path):
    for blocked in (403,429):
        root=tmp_path/str(blocked)
        m=collect(root,getter=lambda u:(blocked,b""),sleep=lambda n:None)
        assert m["requested"]==1
        assert m["blocked"] is True
        assert verify(root)["status"]=="STOP_SOURCE_BLOCKED"

def test_unrecognized_status_page_does_not_guess_endpoint(tmp_path):
    def getter(u):
        return (200,b"<html>no verified historic action</html>") if u==SOURCE_PAGE else (200,fake_json("9999"))
    m=collect(tmp_path/"research",getter=getter,sleep=lambda n:None)
    assert m["requested"]==7
    assert m["discovered_actual_status_action"] is None
    assert m["observed_6149_status_rows"]==0
    assert not m["actual_6149_2008_09_11_stop_day_verified"]
