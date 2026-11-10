"""Fail-closed historical quality report gate for isolated GitHub Actions.

Never promotes provider-only observations into official market coverage.
Returns 0 only after all external quality evidence is independently reviewed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

GATES = (
    "historical_universe",
    "official_calendar",
    "corporate_actions",
    "point_in_time_availability",
    "license",
    "cross_vendor",
)
ACCEPTED_STATES = ("observed", "empty_not_verified", "unavailable", "request_failed",
                   "not_requested_paid_tier")


def evaluate(report: dict, root: Path) -> dict:
    errors = []
    pending = []
    if report.get("schema_version") != 1 or report.get("scope") != "bounded_provider_probe_not_market_coverage":
        errors.append("Unexpected report schema or scope")
    probes = report.get("probes")
    if not isinstance(probes, list) or not 1 <= len(probes) <= 14:
        errors.append("Request count outside the 1–14 request limit")
        probes = []
    for index, item in enumerate(probes):
        if not isinstance(item, dict):
            errors.append(f"Invalid probe entry #{index}")
            continue
        state = item.get("state")
        if state not in ACCEPTED_STATES:
            errors.append(f"Unknown provider result state #{index}")
            continue
        if state in ("unavailable", "request_failed"):
            errors.append(f"Provider response unavailable for probe #{index}")
            continue
        if state == "not_requested_paid_tier":
            request = item.get("request")
            if (not isinstance(request, dict)
                    or request.get("dataset") != "TaiwanStockSuspended"
                    or "data_id" in request
                    or item.get("required_tier") != "Backer/Sponsor"
                    or "file" in item or "sha256" in item):
                errors.append(f"Invalid access restriction evidence #{index}")
            else:
                pending.append("Paid-tier trading suspension data not accessible; official halt evidence required")
            continue
        filename, recorded_digest = item.get("file"), item.get("sha256")
        if (not isinstance(filename, str) or Path(filename).name != filename
                or not re.fullmatch(r"[0-9]{2}_[A-Za-z0-9_]+\.json", filename)):
            errors.append(f"Unsafe or missing raw probe filename #{index}")
            continue
        if not isinstance(recorded_digest, str) or not re.fullmatch(r"[a-f0-9]{64}", recorded_digest):
            errors.append(f"Missing raw response SHA256 #{index}")
            continue
        raw = root / filename
        if not raw.is_file() or raw.is_symlink():
            errors.append(f"Missing raw response bytes #{index}")
            continue
        digest = hashlib.sha256(raw.read_bytes()).hexdigest()
        if digest != recorded_digest:
            errors.append(f"Raw response hash mismatch #{index}")
        if state == "empty_not_verified":
            pending.append(f"Empty response requires coverage classification #{index}")

    actual_requests = report.get("actual_api_requests")
    if actual_requests is not None:
        expected_requests = sum(isinstance(p, dict) and p.get("state") != "not_requested_paid_tier"
                                for p in probes)
        if actual_requests != expected_requests or actual_requests > 14:
            errors.append("API request count does not match audit report")
    gates = report.get("gates", {})
    if not isinstance(gates, dict):
        errors.append("Invalid quality gate mapping")
        gates = {}
    for name in GATES:
        if gates.get(name) != "VERIFIED":
            pending.append(f"Quality gate not verified: {name}")
    if report.get("coverage_denominator") is None:
        pending.append("Official universe/session denominator not established")
    if report.get("quality_review_approved") is not True:
        pending.append("Independent quality review approval is required before scaling")
    if report.get("pattern_labels_enabled") is not False or report.get("trade_simulation_enabled") is not False:
        errors.append("Research guard flags unexpectedly enabled")

    if errors:
        status, code = "STOP_ERROR", 2
    elif pending:
        status, code = "STOP_REVIEW_REQUIRED", 3
    else:
        status, code = "PASS", 0
    return {"status": status, "exit_code": code, "probe_count": len(probes),
            "errors": errors, "pending": pending, "quality_gates": {name: gates.get(name, "MISSING") for name in GATES},
            "next_stage_started": False}


def main() -> int:
    root = Path("history-quality-output")
    report_file = root / "quality_report.json"
    root.mkdir(exist_ok=True)
    try:
        report = json.loads(report_file.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Quality report must be a JSON object")
        result = evaluate(report, root)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        result = {"status": "STOP_ERROR", "exit_code": 2, "probe_count": 0,
                  "errors": ["Missing or unreadable history quality report"], "pending": [],
                  "quality_gates": {}, "next_stage_started": False}
    (root / "quality_gate_result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as out:
            out.write("## TW Volume History Quality — fail-closed\n\n")
            out.write(f"**{result['status']}**; probes: {result['probe_count']}; subsequent phases **not started**.\n\n")
            for item in result["errors"] + result["pending"]:
                out.write(f"- {item}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
