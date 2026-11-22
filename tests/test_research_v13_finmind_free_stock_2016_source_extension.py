"""Offline tests: 2016 stock GETs only after complete verified 2017-19 source census."""
import hashlib
import json
import zipfile

import pytest

from research_backtest import p0_finmind_free_year1_hourly_collector as base
from research_backtest import p0_finmind_free_historical_extension_2017_2019 as prior
from research_backtest import v13_finmind_free_stock_2016_source_extension as m


def predecessor(tmp_path, *, missing=0, corrupt=False):
    path = tmp_path / "2017-19.zip"
    codes = [f"{i:04d}" for i in range(1000, 3176)]
    completed = {
        c: {"state": "ORIGINAL_SOURCE_REPLAYED" if j % 2 else "SOURCE_REVIEW_REQUIRED",
            "archive_run_id": "44945366175",
            "raw_response_sha256": "1" * 64}
        for j, c in enumerate(codes[:len(codes) - missing])
    }
    s = {"schema": prior.SCHEMA, "requested_start": prior.WINDOW_START,
         "requested_end": prior.WINDOW_END, "quality_gate": "STOP_REVIEW_REQUIRED",
         "first_formal_all_market_backtest_enabled": False,
         "candidate_code_list_sha256": base.sha(base.canonical({"codes": codes})),
         "codes": codes, "completed": completed}
    if corrupt:
        s["candidate_code_list_sha256"] = "0" * 64
    blob = json.dumps(s).encode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("state.json", blob)
        z.writestr("_backup_integrity.json", json.dumps({"files": [
            {"path": "state.json", "sha256": hashlib.sha256(blob).hexdigest()}]}))
    return path, codes


def test_2016_cannot_start_until_every_2017_19_code_was_attempted(tmp_path):
    path, _ = predecessor(tmp_path, missing=1)
    with pytest.raises(ValueError, match="incomplete"):
        m.prove_2017_19_complete(path)


def test_completed_source_is_not_formal_ordinary_stock_pit(tmp_path):
    path, _ = predecessor(tmp_path)
    e = m.prove_2017_19_complete(path)
    assert e["predecessor_source_only_completed_codes"] == 2176
    assert e["source_review_required"] == 1088
    assert e["full_historical_ordinary_pit_verified"] is False
    assert e["formal_market_backtest_allowed"] is False


def test_tampered_predecessor_roster_sha_stops(tmp_path):
    path, _ = predecessor(tmp_path, corrupt=True)
    with pytest.raises(ValueError, match="roster SHA"):
        m.prove_2017_19_complete(path)


def test_isolated_2016_context_restores_old_globals_even_after_exception():
    keys = ("SCHEMA", "START", "YEAR1_START", "END")
    old = {k: getattr(base, k) for k in keys}
    with pytest.raises(RuntimeError):
        with m.stock_2016_window():
            assert base.SCHEMA == m.SCHEMA
            assert base.START == base.YEAR1_START == m.START
            assert base.END == m.END
            raise RuntimeError("synthetic failure")
    assert old == {k: getattr(base, k) for k in keys}


def test_2016_stage_never_overuses_shared_token_or_anon(tmp_path, monkeypatch):
    path, _ = predecessor(tmp_path)
    def no_api(*args, **kwargs):
        raise AssertionError("invalid budgets must not reach collector")
    monkeypatch.setattr(base, "collect", no_api)
    for bad in (0, 16, 20, 510, True):
        with pytest.raises(ValueError, match="max 15"):
            m.collect(tmp_path / "i", tmp_path / "o", path, tmp_path / "out",
                      "1234567", token="registered", max_calls=bad)
    with pytest.raises(ValueError, match="Registered FinMind token"):
        m.collect(tmp_path / "i", tmp_path / "o", path, tmp_path / "out",
                  "1234567", token="", max_calls=1)


def test_2016_does_not_accept_2017_checkpoint_in_its_resume(tmp_path):
    path, _ = predecessor(tmp_path)
    with pytest.raises(ValueError, match="isolated 2016"):
        m.validate_2016_resume(path)


def test_2016_source_only_collect_requires_parent_and_correct_interval(tmp_path, monkeypatch):
    pred, codes = predecessor(tmp_path)
    def fake_collect(info, other, previous, out, run_id, token, *, max_calls, **kwargs):
        assert base.START == m.START and base.END == m.END
        assert base.SCHEMA == m.SCHEMA and max_calls == 2
        assert previous is None and token == "registered"
        (out / "state").mkdir(parents=True)
        (out / "qa").mkdir(parents=True)
        (out / "state" / "state.json").write_text(json.dumps({
            "schema": m.SCHEMA, "requested_start": m.START,
            "requested_end": m.END, "codes": codes,
            "quality_gate": "STOP_REVIEW_REQUIRED"}))
        return {"run_id": run_id, "new_stock_source_files_sha_replayed": 2}
    monkeypatch.setattr(base, "collect", fake_collect)
    out = m.collect(tmp_path / "i", tmp_path / "o", pred, tmp_path / "out",
                    "1234567", token="registered", max_calls=2)
    assert out["2016_source_only_not_formal_market_pit"]
    assert out["source_predecessor"]["full_historical_ordinary_pit_verified"] is False
    assert (tmp_path / "out" / "qa" / "stock_2016_source_stage.json").exists()
