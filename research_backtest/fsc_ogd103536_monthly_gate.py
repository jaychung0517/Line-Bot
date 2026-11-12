"""Independent verification of specifically licensed FSC OGD #103536 monthly counts.

Monthly aggregates can bound some omitted EXIT counts, but they never identify
stock codes, security classes or PIT listing intervals, and cannot authorize
a true all-market returns backtest.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.fsc_ogd103536_monthly_exits import (
    DATASET, PORTAL, URL, FIELDS, parse_csv,
)


def evaluate(m: dict, folder: Path) -> dict:
    errors = []
    if (m.get("schema_version") != 1
            or m.get("scope") != "one_licensed_fsc_ogd103536_monthly_aggregate"
            or m.get("dataset_id") != DATASET or m.get("portal_url") != PORTAL
            or m.get("official_csv_url") != URL
            or m.get("license") != "OGDL-Taiwan-1.0"):
        errors.append("Wrong official dataset or license identity")
    for flag in ("company_level_exit_inventory_verified",
                 "as_of_publication_time_verified", "full_historical_months_verified",
                 "historical_universe_verified", "real_market_backtest_enabled"):
        if m.get(flag) is not False:
            errors.append(f"Unverified historical/PIT/instrument flag: {flag}")
    if m.get("state") != "monthly_aggregate_observed":
        errors.append(f"Official CSV not qualified: {m.get('state')}")
    else:
        raw = folder / "original_fsc_103536.csv"
        norm = folder / "normalized_monthly_exit_counts.csv"
        for file, prefix in ((raw, "raw"), (norm, "normalized")):
            if file.is_symlink() or not file.is_file():
                errors.append(f"Missing/symlinked {prefix} CSV")
                continue
            data = file.read_bytes()
            if len(data) != m.get(prefix + "_bytes") or hashlib.sha256(data).hexdigest() != m.get(prefix + "_sha256"):
                errors.append(f"Tampered {prefix} source/normalized SHA256")
        if raw.is_file() and norm.is_file():
            try:
                independently = parse_csv(raw.read_bytes())
                rows = independently.pop("rows")
                for key, value in independently.items():
                    if m.get(key) != value:
                        errors.append(f"Source aggregate normalization mismatch: {key}")
                with norm.open(encoding="utf-8", newline="") as f:
                    rd = csv.DictReader(f)
                    actual = list(rd)
                    if tuple(rd.fieldnames or []) != FIELDS:
                        errors.append("Unexpected normalized monthly aggregate columns")
                    elif actual != [{k: ("" if x[k] is None else str(x[k])) for k in FIELDS} for x in rows]:
                        errors.append("Normalized monthly counts do not replay official raw bytes")
                if m.get("observed_months") != sum(
                        v.get("observed_months", 0) for v in m.get("yearly_observed_counts", {}).values()):
                    errors.append("Annual vs monthly observation count inconsistent")
            except (TypeError, ValueError, UnicodeError, OSError, KeyError):
                errors.append("Unable to independently reparse source counts")
    pending = [
        "Official monthly OGD aggregates have no company IDs; cannot infer delisted issuer inventory",
        "Unobserved months are missing data, not zero listed/terminated companies",
        "Dates and official revision/publication lag are not verified point-in-time trading knowledge",
        "Need independently reconcile 2006–2026 year/month coverage with exchange historical common-stock membership",
        "Do not equate this aggregate count with the retrospective TPEx website's 583 individual termination records",
        "Corporate actions, daily OHLCV coverage, instrument types, exchange sessions and durable backup still unverified",
    ]
    if type(m.get("missing_months_in_span")) is int and m["missing_months_in_span"] > 0:
        pending.append(f"Observed-month span has {m['missing_months_in_span']} missing months; do not fill with zero")
    if type(m.get("missing_termination_count_months")) is int and m["missing_termination_count_months"] > 0:
        pending.append(f"Even retrieved monthly rows lack {m['missing_termination_count_months']} terminated-listing counts; these are UNKNOWN, not zero")
    if type(m.get("observed_months")) is int and m["observed_months"] < 12:
        pending.append("Fewer than 12 months of source history: insufficient for multi-year delisting-denominator claims")
    return {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": 2 if errors else 3, "errors": errors, "pending": pending,
        "observed_months": m.get("observed_months", 0) if not errors else 0,
        "source_start_month": m.get("first_month") if not errors else None,
        "source_end_month": m.get("last_month") if not errors else None,
        "historical_universe_verified": False, "next_stage_started": False,
    }


def main() -> int:
    folder = Path("fsc-103536-output")
    folder.mkdir(exist_ok=True)
    try:
        m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(m, dict):
            raise ValueError("Missing valid source manifest")
        result = evaluate(m, folder)
    except (OSError, TypeError, ValueError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing/invalid FSC OGD #103536 manifest"], "pending": [],
                  "historical_universe_verified": False, "next_stage_started": False}
    (folder / "quality_gate.json").write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                                               encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## FSC OGD #103536 monthly exit-count census: " + result["status"] + "\n\n")
            for s in result["errors"] + result["pending"]:
                f.write("- " + s + "\n")
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
