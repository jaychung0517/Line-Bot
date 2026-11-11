"""Fail-closed evidence audit for a *TWSE-only* historical delisting list.

This evidence cannot upgrade full historical market membership: OTC delisting,
listing start/end histories, security type, corporate actions, and PIT remain open.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.twse_delisted_probe import URL, FIELDNAMES, parse_html


def evaluate(report: dict, out: Path) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1 or
            report.get("scope") != "twse_delisting_ex_post_reconnaissance" or
            report.get("source_url") != URL):
        errors.append("Unexpected official dataset identity or report schema")
    for key in ("historical_membership_verified", "tpex_delist_covered",
                "ordinary_equity_verified", "pit_entry_safe", "backtest_enabled"):
        if report.get(key) is not False:
            errors.append(f"Unreviewed safety flag: {key}")
    if report.get("state") != "observed":
        errors.append("Official TWSE listing-termination response unavailable or schema changed")
    else:
        raw_path = out / "raw_twse_delist.html"
        csv_path = out / "delisted_observations.csv"
        for path, prefix in ((raw_path, "raw"), (csv_path, "csv")):
            if not path.is_file() or path.is_symlink():
                errors.append(f"Missing or symlinked {prefix} evidence")
                continue
            body = path.read_bytes()
            if (hashlib.sha256(body).hexdigest() != report.get(prefix + "_sha256")
                    or len(body) != report.get(prefix + "_bytes")):
                errors.append(f"Tampered {prefix} evidence")
        if raw_path.is_file() and csv_path.is_file():
            try:
                expected = parse_html(raw_path.read_bytes())
                with csv_path.open(encoding="utf-8", newline="") as handle:
                    reader = csv.DictReader(handle)
                    fields = tuple(reader.fieldnames or [])
                    observed = list(reader)
                if fields != FIELDNAMES or len(observed) != len(expected):
                    errors.append("CSV columns or row count mismatch")
                else:
                    for i, (left, right) in enumerate(zip(expected, observed)):
                        if (right["market"], right["stock_id"], right["company_name"],
                                right["delisted_date"], right["security_type_verified"],
                                right["known_at_event_time"]) != (
                                left["market"], left["stock_id"], left["company_name"],
                                left["delisted_date"], "False", "False"):
                            errors.append(f"CSV diverges from official source at record #{i}")
                            break
                if len(expected) != report.get("observations") or len(expected) < 1:
                    errors.append("Delisting observation count mismatch/empty")
                year_counts = {}
                for row in expected:
                    year = row["delisted_date"][:4]
                    year_counts[year] = year_counts.get(year, 0) + 1
                if year_counts != report.get("years"):
                    errors.append("Delisting yearly distribution mismatch")
            except (ValueError, UnicodeError, OSError, KeyError, TypeError):
                errors.append("Failed to independently parse official source evidence")

    pending.extend([
        "TWSE retrospective termination records do not establish point-in-time knowledge at event T",
        "Historical TWSE listed-company start dates, code reuse, and listing segments require independent evidence",
        "TPEx delisted history must be collected and independently validated",
        "Security code/name alone cannot establish ordinary common-share type",
        "Trading suspensions, corporate actions, dividend adjustment, calendar, licensing and other historical quality gates remain open",
    ])
    status = "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED"
    return {"status": status, "exit_code": 2 if errors else 3,
            "errors": errors, "pending": pending, "next_stage_started": False,
            "market_evidence": "TWSE_ONLY_EX_POST",
            "checked_records": report.get("observations", 0) if not errors else 0}


def main() -> int:
    out = Path("twse-delisting-output")
    out.mkdir(exist_ok=True)
    try:
        report = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        result = evaluate(report, out)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing/invalid TWSE termination manifest"], "pending": [],
                  "next_stage_started": False}
    (out / "quality_gate.json").write_text(json.dumps(result, ensure_ascii=False,
                                  sort_keys=True, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(f"## TWSE delisting research: {result['status']}\n\n")
            handle.write("Ex-post historical membership evidence only; no large market backtest.\n\n")
            for issue in result["errors"] + result["pending"]:
                handle.write("- " + issue + "\n")
    print(json.dumps(result, ensure_ascii=False))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
