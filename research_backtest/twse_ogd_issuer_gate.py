"""Verify licensed TWSE issuer CSV source and forbid historical PIT claims."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.twse_ogd_issuer_snapshot import (
    DATASET_ID, PORTAL, URL, OUTPUT_FIELDS, parse_csv,
)


def evaluate(report: dict, root: Path) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1
            or report.get("scope") != "one_licensed_current_twse_company_csv"
            or report.get("portal_dataset_id") != DATASET_ID
            or report.get("portal_dataset_url") != PORTAL
            or report.get("official_resource") != URL
            or report.get("license_from_dataset_metadata") != "OGDL-Taiwan-1.0"):
        errors.append("Unexpected licensed official data source or provenance")
    for flag in ("historical_membership_verified", "security_identity_intervals_verified",
                 "point_in_time_verified", "historical_delisted_covered",
                 "full_market_backtest_enabled"):
        if report.get(flag) is not False:
            errors.append(f"Unsupported historical evidence claim: {flag}")
    if report.get("state") != "issuer_snapshot_observed":
        errors.append(f"Official current-issuer source not accepted: {report.get('state')}")
    else:
        raw = root / "source_current_twse_issuers.csv"
        normalized = root / "normalized_current_issuers.csv"
        for path, prefix in ((raw, "raw"), (normalized, "normalized")):
            if not path.is_file() or path.is_symlink():
                errors.append(f"Missing/symlinked {prefix} source file")
                continue
            b = path.read_bytes()
            if hashlib.sha256(b).hexdigest() != report.get(prefix + "_sha256"):
                errors.append(f"Tampered {prefix} SHA256")
            if len(b) != report.get(prefix + "_bytes"):
                errors.append(f"Incorrect {prefix} byte count")
        if raw.is_file() and normalized.is_file():
            try:
                parsed = parse_csv(raw.read_bytes())
                rows = parsed.pop("rows")
                for key, val in parsed.items():
                    if report.get(key) != val:
                        errors.append(f"Unreproducible derived metadata: {key}")
                with normalized.open(newline="", encoding="utf-8") as f:
                    rd = csv.DictReader(f)
                    actual = list(rd)
                    if tuple(rd.fieldnames or ()) != OUTPUT_FIELDS or actual != rows:
                        errors.append("Normalized issuer fields or records differ from source")
            except (OSError, ValueError, TypeError, UnicodeError):
                errors.append("Cannot independently validate issuer CSV")
    pending.extend([
        "This licensed issuer CSV is only a current snapshot and cannot reconstruct historical deleted issuers",
        "Observing an 上市日期 today does not prove historical membership or availability at event T",
        "Verify company registration identifiers and listing transitions with independent official evidence",
        "Historical delisted issuers, market transfers, reuse, suspensions, company actions and calendar remain incomplete",
        "Use rights of other TWSE web/API endpoints are NOT inherited from dataset 18419",
        "Whole-market historical price study and real return simulation still not authorized",
    ])
    if report.get("state") == "issuer_snapshot_observed":
        for key in ("invalid_codes_or_names", "missing_registration_id",
                    "missing_or_invalid_listing_date", "invalid_listing_date"):
            n = report.get(key)
            if not isinstance(n, int) or n < 0:
                errors.append(f"Invalid missing-value counter: {key}")
            elif n:
                pending.append(f"{key}: {n}; review before identity-interval construction")
    code = 2 if errors else 3
    return {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": code, "errors": errors, "pending": pending,
        "current_issuer_rows_observed": report.get("record_count", 0) if not errors else 0,
        "historical_membership_verified": False,
        "next_stage_started": False,
    }


def main() -> int:
    root = Path("twse-ogd-issuer-output")
    root.mkdir(exist_ok=True)
    try:
        report = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Missing manifest object")
        result = evaluate(report, root)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing/corrupt OGD issuer manifest"], "pending": [],
                  "historical_membership_verified": False, "next_stage_started": False}
    (root / "quality_gate.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Licensed TWSE current issuer snapshot: " + result["status"] + "\n\n")
            for item in result["errors"] + result["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
