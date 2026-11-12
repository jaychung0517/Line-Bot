"""Fail-closed integrity/PIT audit for official licensed OGD #48665 CSV."""
from __future__ import annotations
import csv
import hashlib
import json
import os
import sys
from pathlib import Path
from research_backtest.tpex_ogd_halt_history import DATASET, PORTAL, URL, parse_csv


def evaluate(m: dict, folder: Path) -> dict:
    errors = []
    if (m.get("schema_version") != 1
            or m.get("scope") != "ogd48665_one_halt_announcement_csv"
            or m.get("dataset_id") != DATASET or m.get("portal") != PORTAL
            or m.get("source_url") != URL
            or m.get("license_from_portal") != "OGDL-Taiwan-1.0"):
        errors.append("Wrong license/source identity/schema")
    for key in ("historical_nontradability_census_verified", "point_in_time_verified",
                "historical_universe_verified", "real_backtest_enabled",
                "ordinary_equity_classification_verified"):
        if m.get(key) is not False:
            errors.append(f"Unverified market/PIT claim: {key}")
    if m.get("state") != "announcement_rows_observed":
        errors.append(f"Official open-data CSV not qualified: {m.get('state')}")
    else:
        raw = folder / "raw_halt_announcements.csv"
        cleaned = folder / "normalized_halt_announcements.csv"
        for path, name in ((raw, "raw"), (cleaned, "normalized")):
            if not path.is_file() or path.is_symlink():
                errors.append(f"Missing/symlinked {name} file")
                continue
            b = path.read_bytes()
            if hashlib.sha256(b).hexdigest() != m.get(name + "_sha256") or len(b) != m.get(name + "_bytes"):
                errors.append(f"Hash/size mismatch: {name}")
        if raw.is_file() and cleaned.is_file():
            try:
                parsed = parse_csv(raw.read_bytes())
                rows = parsed.pop("rows")
                for k,v in parsed.items():
                    if m.get(k) != v:
                        errors.append(f"Derived source property mismatch: {k}")
                with cleaned.open(encoding="utf-8", newline="") as f:
                    rd = csv.DictReader(f)
                    saved = list(rd)
                    if list(rd.fieldnames or []) != list(rows[0]) or saved != rows:
                        errors.append("Normalized source differs from original licensed bytes")
            except (OSError, ValueError, TypeError, UnicodeError):
                errors.append("Official source cannot be re-parsed with approved schema")
    if m.get("state") == "announcement_rows_observed":
        if m.get("invalid_dates") or m.get("invalid_codes"):
            errors.append("Unrecognized date/security code fields must not pass as usable evidence")
        if not isinstance(m.get("source_year_counts"), dict) or not m["source_year_counts"]:
            errors.append("Official source-year evidence missing")
        if m.get("row_count") != sum(m.get("source_year_counts", {}).values()):
            errors.append("Unresolved year-only or malformed source-year records")
    pending = [
        "This official CSV's 資料日期 may be a ROC YEAR ONLY, NOT an announcement-day publication timestamp",
        "Source-specific observed-year counts do not prove all years of historical trading halts were supplied",
        "Securities include non-four-digit codes; ordinary-share classification is NOT verified",
        "Historical announcements are NOT proof of complete daily suspension or tradability for each security",
        "No publication timestamp/revision record to prove information available at historic entry time",
        "Need source coverage by year and independent trading-date/calendar reconciliation",
        "An absent suspension record must never be interpreted as 'tradable'",
        "Source-specific OGD #48665 license does NOT authorize bulk scraping of separate TPEx delisting website",
        "Complete all-market OHLCV, corporate actions, security identity intervals and durable backup remain unverified",
    ]
    for key in ("invalid_dates", "invalid_codes"):
        if isinstance(m.get(key), int) and m[key] > 0:
            pending.append(f"Unqualified source {key}: {m[key]} rows need independent review")
    return {"status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
            "exit_code": 2 if errors else 3, "errors": errors, "pending": pending,
            "rows_observed": m.get("row_count", 0) if not errors else 0,
            "daily_tradability_verified": False, "next_stage_started": False}


def main() -> int:
    out = Path("tpex-ogd48665-output")
    out.mkdir(exist_ok=True)
    try:
        m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(m, dict):
            raise ValueError("Invalid manifest")
        verdict = evaluate(m, out)
    except (OSError, ValueError, TypeError):
        verdict = {"status": "STOP_ERROR", "exit_code": 2,
                   "errors": ["Missing/invalid OGD #48665 source manifest"], "pending": [],
                   "daily_tradability_verified": False, "next_stage_started": False}
    (out / "quality_gate.json").write_text(json.dumps(verdict, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## OGD #48665 halt evidence: " + verdict["status"] + "\n\n")
            for s in verdict["errors"] + verdict["pending"]:
                f.write("- " + s + "\n")
    print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
    return verdict["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
