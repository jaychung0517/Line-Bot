"""No-network regression tests for SHA-gated 2017-2019 stock-source pilot."""
from pathlib import Path
import hashlib
import json
import zipfile
import pytest
from research_backtest import p0_finmind_free_historical_extension_2017_2019 as m
from research_backtest import p0_finmind_free_year1_hourly_collector as base


def old_archive(tmp_path, *, state="valid", tamper=False, backup_manifest=True):
    p = tmp_path / "source_2020_22.zip"
    codes = [f"{i:04d}" for i in range(1000, 3176)]
    prior = {
        "schema": m.PARENT_SCHEMA if state != "wrong" else "WRONG",
        "requested_start": "2020-01-01",
        "requested_end": "2022-12-31",
        "quality_gate": "STOP_REVIEW_REQUIRED",
        "first_formal_all_market_backtest_enabled": False,
        "codes": codes,
        "completed": {
            c: {
                "state": "ORIGINAL_SOURCE_REPLAYED" if i < 1929 else "SOURCE_REVIEW_REQUIRED",
                "source_observed": {
                    "priced_valid_source_bars": 700 if i < 1929 else 0
                }
            } for i, c in enumerate(codes)
        },
    }
    payload = json.dumps(prior, sort_keys=True).encode()
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("state.json", payload)
        if backup_manifest:
            d = "BAD" if tamper else hashlib.sha256(payload).hexdigest()
            z.writestr("_backup_integrity.json",
                       json.dumps({"files": [{"path": "state.json", "sha256": d}]}))
    return p


def test_parent_review_is_recorded_but_does_not_fake_formal_stock_pit(tmp_path):
    out = m.prove_2020_22_source_before_older_extension(old_archive(tmp_path))
    assert out["replayed_codes"] == 1929
    assert out["review_codes"] == 247
    assert out["priced_source_rows"] > 1_000_000
    assert out["source_pilot_allowed"] is True
    assert out["investment_backtest_allowed"] is False


def test_tampered_or_wrong_parent_is_refused_before_provider_calls(tmp_path):
    with pytest.raises(ValueError, match="integrity"):
        m.prove_2020_22_source_before_older_extension(old_archive(tmp_path, tamper=True))
    with pytest.raises(ValueError, match="identity"):
        m.prove_2020_22_source_before_older_extension(old_archive(tmp_path, state="wrong"))


def test_resume_accepts_only_2017_2019_isolated_checkpoint(tmp_path):
    p = tmp_path / "prev.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("state.json", json.dumps({
            "schema": m.SCHEMA, "requested_start": m.WINDOW_START,
            "requested_end": m.WINDOW_END,
        }))
    m.verify_prior_new_window(p)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("state.json", json.dumps({
            "schema": m.PARENT_SCHEMA, "requested_start": "2020-01-01",
            "requested_end": "2022-12-31",
        }))
    with pytest.raises(ValueError, match="cannot reuse"):
        m.verify_prior_new_window(p)


def test_window_context_restored_after_error():
    before = {name: getattr(base, name) for name in ("SCHEMA", "START", "YEAR1_START", "END")}
    with pytest.raises(RuntimeError):
        with m.historic_window():
            assert base.START == "2017-01-01"
            assert base.END == "2019-12-31"
            assert base.SCHEMA == m.SCHEMA
            raise RuntimeError("fake test error")
    assert before == {name: getattr(base, name) for name in before}


def test_hard_max_request_budget_and_registered_token_before_get(tmp_path, monkeypatch):
    pred = old_archive(tmp_path)
    calls = []
    def no_provider(*args, **kwargs):
        calls.append(1)
        raise AssertionError("provider API must not be called")
    monkeypatch.setattr(base, "collect", no_provider)
    for budget in (0, 376, 510):
        with pytest.raises(ValueError, match="375 GETs"):
            m.collect(Path("info"),Path("other"),pred,tmp_path/"out","123",max_calls=budget,token="registered")
    with pytest.raises(ValueError, match="Registered FinMind token"):
        m.collect(Path("info"),Path("other"),pred,tmp_path/"out","123",max_calls=10,token="")
    assert calls == []


def test_limited_pilot_is_never_investment_return_and_does_not_use_other_window(tmp_path, monkeypatch):
    pred = old_archive(tmp_path)
    codes = json.loads(zipfile.ZipFile(pred).read("state.json"))["codes"]
    def fake_collect(info,other,prev,out,run_id,token,*,max_calls,**kwargs):
        assert base.SCHEMA == m.SCHEMA
        assert base.START == "2017-01-01"
        assert base.END == "2019-12-31"
        assert max_calls == 3
        assert token == "registered"
        (out/"state").mkdir(parents=True,exist_ok=True)
        (out/"qa").mkdir(parents=True,exist_ok=True)
        (out/"state/state.json").write_text(json.dumps({
            "schema":m.SCHEMA, "requested_start":m.WINDOW_START,
            "requested_end":m.WINDOW_END, "codes":codes,
        }),encoding="utf-8")
        return {"run_id":run_id,"provider_stop_reason":"PILOT_MAX_3"}
    monkeypatch.setattr(base,"collect",fake_collect)
    result=m.collect(Path("info"),Path("other"),pred,tmp_path/"out","123",max_calls=3,token="registered")
    assert result["market_index_2017_2019_collected"] is False
    assert result["not_a_formal_investment_result"] is True
    assert result["predecessor_source_quality"]["full_stock_PIT_accepted"] is False
    assert (tmp_path/"out/qa/2017_2019_source_pilot.json").exists()
