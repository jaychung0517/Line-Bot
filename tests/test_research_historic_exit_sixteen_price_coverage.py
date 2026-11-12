"""No-live-network synthetic tests for frozen 16-episode historical coverage."""
import datetime as dt
import io
import json
import urllib.error
import zipfile

import pytest

import research_backtest.historic_exit_sixteen_price_coverage as mod
from research_backtest.historic_exit_cohort_selector import (
    ARCHIVE_SHA256 as CROSSWALK_SHA, SEED, canonical_json, digest, request_window
)


def sixteen_plan():
    result = []
    for code in range(4000, 4016):
        exit_date = "2020-01-01"
        first, last = request_window(dt.date.fromisoformat(exit_date))
        result.append({
            "stock_id": str(code), "retrospective_exit_date": exit_date,
            "request_start": first, "request_end": last,
            "source_alignment": "BOTH_DATE_AGREE",
            "stratum": "2016-2020|BOTH_DATE_AGREE",
            "issuer_identity": "NOT_VERIFIED", "ordinary_share": "NOT_VERIFIED",
            "historic_venue_and_session_pit": "NOT_VERIFIED",
            "corporate_actions_and_adjusted_returns": "NOT_VERIFIED",
        })
    return result


def synthetic_zip(plan=None, change=None):
    plan = sixteen_plan() if plan is None else plan
    cohort_bytes = canonical_json(plan)
    manifest = {
        "selection_protocol": SEED, "selected_n": 16,
        "source_candidate_rows_n": 262,
        "original_artifact_zip_sha256": CROSSWALK_SHA,
        "cohort_file_sha256": digest(cohort_bytes),
        "cohort_file_bytes": len(cohort_bytes),
        "quality_status": "STOP_REVIEW_REQUIRED",
        "provider_price_calls_made": 0,
        "uses_returns_or_volume_to_select": False,
    }
    gate = {"status": "STOP_REVIEW_REQUIRED", "errors": [],
            "preregistered_selection_reproducible": True,
            "sample_is_verified_common_stock_or_pit_universe": False,
            "new_market_data_fetched": False}
    if change:
        change(manifest, gate)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("cohort.json", cohort_bytes)
        z.writestr("manifest.json", canonical_json(manifest))
        z.writestr("quality_gate.json", canonical_json(gate))
    return stream.getvalue(), digest(cohort_bytes)


def fake_510_prices(code, start, end):
    source = []
    for i in range(510):
        day = (dt.date(2017, 1, 1) + dt.timedelta(days=i)).isoformat()
        source.append({
            "date": day, "stock_id": code,
            "open": 10, "max": 12, "min": 9, "close": 11,
            "Trading_Volume": 10000 if i == 509 else 1000,
            "Trading_money": 100000,
        })
    return source


def test_archive_sha_both_external_and_inner_required():
    blob, cohort_sha = synthetic_zip()
    with pytest.raises(ValueError, match="SHA256"):
        mod.verified_cohort_zip(blob)
    plan, proof = mod.verified_cohort_zip(
        blob, expected_sha=digest(blob), expected_cohort_sha=cohort_sha
    )
    assert len(plan) == 16
    assert proof["cohort_sha256"] == cohort_sha

    def bad_source(m, g):
        m["original_artifact_zip_sha256"] = "0" * 64
    modified, sha = synthetic_zip(change=bad_source)
    with pytest.raises(ValueError, match="manifest/gate"):
        mod.verified_cohort_zip(
            modified, expected_sha=digest(modified), expected_cohort_sha=sha
        )


def test_request_bounding_and_not_yet_verified_identity():
    rows = sixteen_plan()
    assert len({(r["stock_id"], r["retrospective_exit_date"]) for r in rows}) == 16
    assert all(r["request_end"] < r["retrospective_exit_date"] for r in rows)
    assert all(r["issuer_identity"] == "NOT_VERIFIED" for r in rows)
    rows[0]["request_end"] = "2020-01-01"
    blob, inner_hash = synthetic_zip(rows)
    with pytest.raises(ValueError, match="window"):
        mod.verified_cohort_zip(
            blob, expected_sha=digest(blob), expected_cohort_sha=inner_hash
        )


def test_build_and_independent_replay_of_real_source_schema(monkeypatch, tmp_path):
    plan = sixteen_plan()
    monkeypatch.setattr(mod, "verified_cohort_zip", lambda data: (plan, {"test": "synthetic"}))
    out = tmp_path / "inventory"
    manifest = mod.build_inventory(
        b"fixture", out, fetch_fn=fake_510_prices, sleep_fn=lambda _: None
    )
    assert manifest["summary"]["episodes_frozen"] == 16
    assert manifest["summary"]["with_prior_500_observed_bars"] == 16
    assert manifest["summary"]["red_2x_signal_days_after_500_bars"] == 16
    assert manifest["summary"]["valid_price_bars"] == 510 * 16
    assert all(not manifest[k] for k in mod.UNVERIFIED)
    gate = mod.verify(out, b"fixture")
    assert gate["errors"] == []
    assert gate["status"] == "STOP_REVIEW_REQUIRED"
    assert not gate["adjusted_executable_pnl_valid"]

    original = out / "normalized" / "4000_2020-01-01.csv"
    original.write_text("tampered row\n", encoding="utf-8")
    bad_gate = mod.verify(out, b"fixture")
    assert bad_gate["status"] == "STOP_ERROR"
    assert bad_gate["errors"]


def test_empty_source_keeps_denominator_and_no_false_zero_return(monkeypatch, tmp_path):
    plan = sixteen_plan()
    monkeypatch.setattr(mod, "verified_cohort_zip", lambda data: (plan, {"test": "synthetic"}))
    out = tmp_path / "empty"
    manifest = mod.build_inventory(b"fixture", out, fetch_fn=lambda *a: [],
                                   sleep_fn=lambda _: None)
    assert manifest["summary"]["episodes_reported"] == 16
    assert manifest["summary"]["source_status_counts"]["NO_PROVIDER_ROWS"] == 16
    assert manifest["summary"]["with_prior_500_observed_bars"] == 0
    assert mod.verify(out, b"fixture")["status"] == "STOP_REVIEW_REQUIRED"


def test_403_429_provider_blocking_does_not_probe_other_symbols(monkeypatch, tmp_path):
    plan = sixteen_plan()
    monkeypatch.setattr(mod, "verified_cohort_zip", lambda data: (plan, {"test": "synthetic"}))
    requests = []
    def stop(code, start, end):
        requests.append(code)
        raise mod.ProviderBlocked("rate limited")
    out = tmp_path / "blocked"
    manifest = mod.build_inventory(b"fixture", out, fetch_fn=stop,
                                   sleep_fn=lambda _: None)
    assert requests == ["4000"]
    assert manifest["summary"]["price_requests_issued"] == 1
    assert manifest["summary"]["source_status_counts"]["NOT_REQUESTED_PROVIDER_BLOCKED"] == 15
    gate = mod.verify(out, b"fixture")
    assert gate["status"] == "STOP_SOURCE_BLOCKED"
    assert not gate["errors"]


@pytest.mark.parametrize("http_status", [400, 401, 403, 429])
def test_actual_provider_denial_does_not_retry(monkeypatch, http_status):
    attempts = []
    def forbidden(*args, **kwargs):
        attempts.append(1)
        raise urllib.error.HTTPError("https://api.finmindtrade.com", http_status,
                                     "not available", {}, None)
    monkeypatch.setattr(mod.urllib.request, "urlopen", forbidden)
    with pytest.raises(mod.ProviderBlocked):
        mod.provider_price("2330", "2020-01-01", "2020-12-31",
                           sleep_fn=lambda _: None)
    assert len(attempts) == 1


def test_no_market_call_before_zip_verified(tmp_path):
    invoked = []
    def no_network(*args, **kwargs):
        invoked.append(1)
        return []
    with pytest.raises(ValueError, match="SHA256"):
        mod.build_inventory(b"untrusted", tmp_path / "not_created",
                            fetch_fn=no_network, sleep_fn=lambda _: None)
    assert invoked == []
    assert not (tmp_path / "not_created").exists()


def test_bad_source_row_count_fails_closed():
    with pytest.raises(ValueError, match="excessive"):
        mod.canonical_source([{"a": 1}] * (mod.MAX_SOURCE_ROWS + 1))
    with pytest.raises(ValueError, match="non-list"):
        mod.canonical_source({"response": []})
