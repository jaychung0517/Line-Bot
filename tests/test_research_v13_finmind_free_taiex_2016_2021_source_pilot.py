"""Offline guards for 2016–2021/08 index source, never accept total return."""
import json
from pathlib import Path
import pytest
from research_backtest import v13_finmind_free_taiex_2016_2021_source_pilot as m
from research_backtest import v13_finmind_free_taiex_2021_2026_resumable_collector as base


def test_market_window_nonoverlap_and_base_globals_restored():
    before = {n: getattr(base, n) for n in ("START","END","SCHEMA","PILOT_DATES","MAX_CALLS","QUOTA_SAFETY_BUFFER")}
    with m.isolated_earlier_index_window():
        assert base.START == "2016-01-01"
        assert base.END == "2021-08-31"
        assert base.DATASET == "TaiwanVariousIndicators5Seconds"
        assert base.PILOT_DATES == m.PILOT_DATES
        assert base.MAX_CALLS == 125
        assert base.QUOTA_SAFETY_BUFFER == 100
    assert before == {n: getattr(base, n) for n in before}


def test_2016_2021_pilot_cannot_overuse_shared_token(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise AssertionError("Source request should be blocked")
    monkeypatch.setattr(base, "collect", fail)
    for invalid in (0, 126, 510):
        with pytest.raises(ValueError, match="max 125"):
            m.collect(tmp_path/"calendar.zip", None, tmp_path/"out",
                      "1234567", max_calls=invalid)


def test_pilot_then_resume_only_with_own_market_checkpoint(tmp_path, monkeypatch):
    out = tmp_path/"out"
    events = []
    monkeypatch.setattr(base, "calendar_from_verified_zip",
                        lambda _: list(m.PILOT_DATES))
    monkeypatch.setattr(base, "prior_state", lambda a,b: {"pilot_verified": False})
    def fake_source(calendar, prior, path, run_id, *, pilot, max_calls, **kwargs):
        events.append((base.SCHEMA,base.START,base.END,pilot,max_calls))
        (path/"qa").mkdir(parents=True)
        return {"stop_reason": "SOURCE_PILOT_TEST", "new_api_calls": 0}
    monkeypatch.setattr(base, "collect", fake_source)
    result = m.collect(tmp_path/"calendar.zip",None,out,"1234567",max_calls=2)
    assert events == [(m.SCHEMA,m.START,m.END,True,2)]
    assert result["official_full_history_PIT_accepted"] is False
    assert result["index_is_spot_price_not_total_return"] is True
    assert json.loads((out/"qa/older_market_source_contract.json").read_text())[
        "can_use_for_formal_market_ema"] is False


def test_cannot_claim_formal_acceptance_even_when_provider_source_parses():
    day="2019-01-02"
    raw=json.dumps({"status":200,"data":[
        {"date":day+" 09:00:00","TAIEX":9000.0},
        {"date":day+" 13:30:00","TAIEX":9100.0},
    ]}).encode()
    a=base.parse_day(raw,day)
    assert a["official_133000_close_candidate"]==9100
    assert a["is_official_whole_history_certified"] is False
    bad=json.dumps({"status":200,"data":[{"date":day+" 13:30:00","total_return_index":9100}]}).encode()
    with pytest.raises(ValueError,match="spot index"):
        base.parse_day(bad,day)
