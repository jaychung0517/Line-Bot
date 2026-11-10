"""Fail closed on official source gaps, transient outages, and unverified history."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

from research_backtest.official_market_probe import SOURCES, GATES, MAX_ATTEMPTS


def evaluate(report: dict, out: Path) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1
            or report.get("scope") != "bounded_official_public_probe_not_market_coverage"
            or report.get("official_first") is not True):
        errors.append("Unexpected or nonofficial quality report")
    entries = report.get("sources")
    if not isinstance(entries, list) or len(entries) != len(SOURCES):
        errors.append("Official source inventory missing/changed")
        entries = []
    for i, (name, url, market, coverage_policy) in enumerate(SOURCES):
        if i >= len(entries) or not isinstance(entries[i], dict):
            errors.append(f"Missing official source entry #{i}")
            continue
        entry = entries[i]
        if any(entry.get(k) != value for k, value in (
            ("name", name), ("url", url), ("market", market),
            ("coverage_policy", coverage_policy))):
            errors.append(f"Official source identity mismatch #{i}")
            continue
        state = entry.get("state")
        attempts = entry.get("attempts")
        if not isinstance(attempts, int) or isinstance(attempts, bool) or not 1 <= attempts <= MAX_ATTEMPTS:
            errors.append(f"Invalid request-attempt accounting #{i}")
        if state == "request_failed":
            errors.append(f"Official source unavailable #{i}: {name} (HTTP {entry.get('http_status')})")
            continue
        if state not in ("observed", "empty_not_verified", "schema_invalid"):
            errors.append(f"Unrecognized official API state #{i}")
            continue
        filename, digest = entry.get("file"), entry.get("sha256")
        if (filename != f"{i:02d}_{name}.json"
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            errors.append(f"Missing raw response metadata #{i}")
            continue
        raw = out / filename
        if not raw.is_file() or raw.is_symlink():
            errors.append(f"Missing raw response #{i}")
            continue
        content = raw.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest or len(content) != entry.get("bytes"):
            errors.append(f"Raw response integrity mismatch #{i}")
        if state == "schema_invalid":
            errors.append(f"Official API schema unsupported #{i}: {name}")
        if state == "empty_not_verified":
            pending.append(f"Empty official response needs independent explanation: {name}")
        pending.append(f"Official endpoint has limited/unverified historical window: {name}")
    gates = report.get("gates")
    if not isinstance(gates, dict):
        gates = {}
        errors.append("Missing historical quality gate map")
    for name in GATES:
        if gates.get(name) != "VERIFIED":
            pending.append(f"Not verified: {name}")
    if report.get("coverage_denominator") is None:
        pending.append("Official instrument-day coverage denominator missing")
    if report.get("quality_review_approved") is not True:
        pending.append("Independent evidence review required")
    if report.get("pattern_labels_enabled") is not False or report.get("trade_simulation_enabled") is not False:
        errors.append("Trading or real-market pattern flags unexpectedly enabled")
    status, code = ("STOP_ERROR", 2) if errors else (("STOP_REVIEW_REQUIRED", 3) if pending else ("PASS", 0))
    return {"status": status, "exit_code": code, "errors": errors, "pending": pending,
            "checked_sources": len(entries), "next_stage_started": False,
            "quality_gates": {k: gates.get(k, "MISSING") for k in GATES}}


def main() -> int:
    folder = Path("history-quality-output")
    folder.mkdir(exist_ok=True)
    try:
        report = json.loads((folder / "quality_report.json").read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Missing valid object report")
        result = evaluate(report, folder)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2, "errors": ["Missing/invalid official report"],
                  "pending": [], "next_stage_started": False, "checked_sources": 0}
    (folder / "quality_gate_result.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write("## TWSE + TPEx Historical QA: " + result["status"] + "\n\n")
            file.write("**No real-market pattern research or trading was started.**\n\n")
            for line in result["errors"] + result["pending"]:
                file.write("- " + line + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
