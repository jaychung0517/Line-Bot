"""TW Volume official TPEx delisting first-page fail-closed audit."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.tpex_delisted_rows_probe import URL, PARAMS, summarize


def evaluate(report: dict, out: Path) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1
            or report.get("scope") != "tpex_official_delisted_first_ten_rows_only"
            or report.get("official_source") != URL
            or report.get("http_method") != "POST"
            or report.get("request_params") != PARAMS):
        errors.append("Official URL/POST parameters/limited scope mismatch")
    for key in ("historical_universe_verified", "license_verified",
                "backtest_enabled", "market_data_collected"):
        if report.get(key) is not False:
            errors.append(f"Unreviewed safety assertion: {key}")
    if report.get("state") not in ("page_rows_observed", "no_rows_unverified"):
        errors.append(f"Official first-page request failed: {report.get('state')}")
    else:
        path = out / "first_page_official.json"
        if path.is_symlink() or not path.is_file():
            errors.append("Missing or symlinked official JSON response")
        else:
            raw = path.read_bytes()
            if (hashlib.sha256(raw).hexdigest() != report.get("raw_sha256")
                    or len(raw) != report.get("raw_bytes")):
                errors.append("Raw TPEx response hash/length mismatch")
            try:
                checked = summarize(raw)
                for key in ("state", "page_records", "total_count_unverified",
                            "official_headers", "sample_rows_uninterpreted",
                            "full_historical_coverage_verified", "issuer_type_verified",
                            "listing_interval_verified", "point_in_time_verified"):
                    if checked.get(key) != report.get(key):
                        errors.append(f"Derived TPEx JSON field differs: {key}")
            except (ValueError, UnicodeError, TypeError):
                errors.append("Official TPEx response changed/unparseable")
    pending.extend([
        "First 10 retrospective delisting rows cannot establish TPEx historical membership completeness",
        "Inspect official fields, code/date/reason and verify several dated notices independently",
        "Server paging and annual coverage not yet independently validated; do not auto-fetch later pages",
        "Transfers, stock identity reuse, security type and point-in-time availability still unverified",
        "TWSE/TPEx historic listing intervals, prices, trading suspensions, corporate actions and retention/license gates remain unverified",
    ])
    return {"status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
            "exit_code": 2 if errors else 3, "errors": errors, "pending": pending,
            "verified_first_page_rows": report.get("page_records", 0) if not errors else 0,
            "next_stage_started": False, "full_market_backtest_enabled": False}


def main() -> int:
    out = Path("tpex-delisted-rows-output")
    out.mkdir(exist_ok=True)
    try:
        report = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        result = evaluate(report, out)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing/invalid official TPEx JSON manifest"], "pending": [],
                  "next_stage_started": False}
    (out / "quality_gate.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## TPEx official termination 10-row probe: " + result["status"] + "\n\n")
            for item in result["errors"] + result["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main()
);
