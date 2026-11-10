"""Offline fail-closed coverage tests; no provider access or secrets."""
import hashlib
import json

from research_backtest.history_auto_gate import GATES, evaluate


def fixture(tmp_path):
    payload = b'{"status":200,"data":[{"date":"2020-01-02"}]}'
    fname = "00_TaiwanStockPrice_2330.json"
    (tmp_path / fname).write_bytes(payload)
    probe = {"state": "observed", "file": fname, "sha256": hashlib.sha256(payload).hexdigest()}
    report = {"schema_version": 1, "scope": "bounded_provider_probe_not_market_coverage",
              "probes": [probe], "gates": dict.fromkeys(GATES, "NOT_VERIFIED"),
              "coverage_denominator": None, "quality_review_approved": False,
              "pattern_labels_enabled": False, "trade_simulation_enabled": False}
    return report


def test_unverified_gates_stop_for_human_review(tmp_path):
    report = fixture(tmp_path)
    outcome = evaluate(report, tmp_path)
    assert outcome["status"] == "STOP_REVIEW_REQUIRED"
    assert outcome["exit_code"] == 3 and not outcome["next_stage_started"]
    assert all(name in outcome["quality_gates"] for name in GATES)


def test_provider_request_failure_stops_with_error(tmp_path):
    report = fixture(tmp_path)
    report["probes"].append({"state": "request_failed"})
    outcome = evaluate(report, tmp_path)
    assert outcome["status"] == "STOP_ERROR" and outcome["exit_code"] == 2


def test_hash_tampering_stops(tmp_path):
    report = fixture(tmp_path)
    (tmp_path / "00_TaiwanStockPrice_2330.json").write_text("modified")
    assert evaluate(report, tmp_path)["status"] == "STOP_ERROR"


def test_unreviewed_fabricated_verification_not_accepted(tmp_path):
    report = fixture(tmp_path)
    report["gates"] = dict.fromkeys(GATES, "VERIFIED")
    report["coverage_denominator"] = 100
    assert evaluate(report, tmp_path)["status"] == "STOP_REVIEW_REQUIRED"


def test_no_automatic_trading_approval(tmp_path):
    report = fixture(tmp_path)
    report["trade_simulation_enabled"] = True
    assert evaluate(report, tmp_path)["status"] == "STOP_ERROR"


def test_too_many_requests_are_rejected(tmp_path):
    report = fixture(tmp_path)
    report["probes"] = report["probes"] * 15
    assert evaluate(report, tmp_path)["status"] == "STOP_ERROR"


def test_unknown_report_schema_stops(tmp_path):
    report = fixture(tmp_path)
    report["schema_version"] = 999
    assert evaluate(report, tmp_path)["status"] == "STOP_ERROR"


def test_unavailable_provider_stops(tmp_path):
    report = fixture(tmp_path)
    report["probes"][0] = {"state": "unavailable"}
    assert evaluate(report, tmp_path)["status"] == "STOP_ERROR"


def test_missing_raw_file_stops(tmp_path):
    report = fixture(tmp_path)
    (tmp_path / "00_TaiwanStockPrice_2330.json").unlink()
    assert evaluate(report, tmp_path)["status"] == "STOP_ERROR"


def test_invalid_paid_tier_skip_cannot_bypass_raw_hash_requirement(tmp_path):
    report = fixture(tmp_path)
    report["probes"].append({
        "state": "not_requested_paid_tier",
        "required_tier": "Backer/Sponsor",
        "request": {"dataset": "TaiwanStockPrice", "start_date": "2022-01-01"},
    })
    result = evaluate(report, tmp_path)
    assert result["status"] == "STOP_ERROR"
    assert any("access restriction" in message for message in result["errors"])


def test_restricted_data_cannot_be_marked_verified(tmp_path):
    report = fixture(tmp_path)
    report["probes"].append({
        "state": "not_requested_paid_tier",
        "required_tier": "Backer/Sponsor",
        "request": {"dataset": "TaiwanStockSuspended", "start_date": "2022-01-01"},
    })
    report["gates"] = dict.fromkeys(GATES, "VERIFIED")
    report["coverage_denominator"] = 2
    report["quality_review_approved"] = True
    report["actual_api_requests"] = 1
    result = evaluate(report, tmp_path)
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert any("suspension" in message for message in result["pending"])
    assert result["next_stage_started"] is False
