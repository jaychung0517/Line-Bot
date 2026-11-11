"""Fail-closed dual TPEx year/ALL filter evidence audit, not historical membership approval."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.tpex_delisted_year_probe import (
    FILTERS, FORM_BASE, URL, summarize_year,
)


def evaluate(report: dict, root: Path) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1
            or report.get("scope") != "two_official_tpex_first_pages_not_bulk"
            or report.get("source") != URL):
        errors.append("Unapproved TPEx official year-probe identity")
    for key in ("historical_universe_verified", "listings_and_code_reuse_verified",
                "pit_verified", "license_verified", "backtest_enabled"):
        if report.get(key) is not False:
            errors.append(f"Unverified research safety flag: {key}")
    entries = report.get("filters")
    if not isinstance(entries, list) or len(entries) != len(FILTERS):
        errors.append("Official year filters missing or modified")
        entries = []
    for index, filter_name in enumerate(FILTERS):
        if index >= len(entries) or not isinstance(entries[index], dict):
            errors.append(f"Missing year-filter source #{index}")
            continue
        entry = entries[index]
        if (entry.get("filter") != filter_name
                or entry.get("request_params") != dict(FORM_BASE, date=filter_name)):
            errors.append(f"Unexpected TPEx filter parameters #{index}")
            continue
        if entry.get("state") not in ("page_rows_observed", "no_rows_unverified"):
            errors.append(f"Official TPEx {filter_name} source unavailable/unqualified")
            continue
        name = f"{index:02d}_tpex_delisted_{filter_name}.json"
        file = root / name
        if entry.get("raw_file") != name or not file.is_file() or file.is_symlink():
            errors.append(f"Missing raw response: {filter_name}")
            continue
        raw = file.read_bytes()
        if (hashlib.sha256(raw).hexdigest() != entry.get("raw_sha256")
                or len(raw) != entry.get("raw_bytes")):
            errors.append(f"Raw response tampered: {filter_name}")
        try:
            parsed = summarize_year(raw, filter_name)
            for key in ("state", "official_headers", "sample_rows_uninterpreted",
                        "table_total_count_unverified", "date_preview_iso",
                        "observed_first_page_records", "full_history_verified"):
                if entry.get(key) != parsed.get(key):
                    errors.append(f"{filter_name}: normalized evidence diverges for {key}")
        except (ValueError, UnicodeError, TypeError):
            errors.append(f"{filter_name}: unexpected JSON schema or invalid year")
    pending.extend([
        "Year 2025 and ALL first pages only: historical TPEx termination coverage incomplete",
        "Official earliest selectable page year and pre-2021 delisted listings require independent investigation",
        "Server pagination metadata is retrospective and not an unbiased membership denominator",
        "Transfer-to-TWSE, mergers, code reuse and ordinary-equity classification unverified",
        "Announcement publication time, historical prices, corporate actions and data usage permissions pending",
    ])
    status = "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED"
    return {"status": status, "exit_code": 2 if errors else 3,
            "errors": errors, "pending": pending, "checked_filters": len(entries),
            "next_stage_started": False, "all_market_backtest_enabled": False}


def main() -> int:
    root = Path("tpex-delisted-years-output")
    root.mkdir(exist_ok=True)
    try:
        data = json.loads((root / "year_manifest.json").read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Missing valid manifest")
        status = evaluate(data, root)
    except (OSError, ValueError, TypeError):
        status = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing TPEx official year-filter manifest"], "pending": [],
                  "next_stage_started": False}
    (root / "quality_gate.json").write_text(
        json.dumps(status, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## TPEx year/ALL first-page audit: " + status["status"] + "\n\n")
            for entry in status["errors"] + status["pending"]:
                f.write("- " + entry + "\n")
    print(json.dumps(status, ensure_ascii=False, sort_keys=True))
    return status["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
