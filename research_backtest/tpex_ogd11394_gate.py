"""Fail closed: OGD #11394 application is NOT complete issuer/PIT listing."""
from __future__ import annotations
import csv
import hashlib
import json
import os
import sys
from pathlib import Path
from research_backtest.tpex_ogd11394_applications import (
    DATASET, PORTAL, URL, FLAGS, FIELDS, parse)


def evaluate(m, out):
    errors = []
    if (m.get("schema_version") != 1 or m.get("dataset_id") != DATASET or
        m.get("government_portal") != PORTAL or m.get("official_csv_url") != URL or
        m.get("portal_license") != "OGDL-Taiwan-1.0"):
        errors.append("Official government source identity changed")
    for key in FLAGS:
        if m.get(key) is not False:
            errors.append("Unreviewed issuer/tradability/PIT flag " + key)
    if m.get("state") != "licensed_tpex_application_source_observed":
        errors.append("Official application CSV unavailable/schema unverified: " + str(m.get("state")))
    else:
        files = [(out / "original.csv", "original"), (out / "normalized.csv", "normalized")]
        for path, key in files:
            if path.is_symlink() or not path.is_file():
                errors.append("Missing/symlinked " + key + " source")
                continue
            raw = path.read_bytes()
            if len(raw) != m.get(key + "_bytes") or hashlib.sha256(raw).hexdigest() != m.get(key + "_sha256"):
                errors.append("Source modified after collection: " + key)
        if not errors:
            try:
                original = parse(files[0][0].read_bytes())
                rows = original.pop("rows")
                for key, value in original.items():
                    if m.get(key) != value:
                        errors.append("Original-source replay mismatch: " + key)
                with files[1][0].open(encoding="utf-8", newline="") as f:
                    reader = csv.DictReader(f)
                    actual = list(reader)
                derived = [{key: ("False" if row[key] is False else
                                   "" if row[key] is None else str(row[key])) for key in FIELDS}
                           for row in rows]
                if tuple(reader.fieldnames or ()) != FIELDS or actual != derived:
                    errors.append("Normalized CSV does not match source evidence")
            except (ValueError, UnicodeError, OSError, TypeError, KeyError):
                errors.append("Independent raw-source reparse failed")
    return {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": 2 if errors else 3, "errors": errors,
        "pending": [
            "Application is not evidence of successful TPEx listing unless actual date verified",
            "Source-reported trading date may be retrospective; not confirmed historic first fill or PIT publication",
            "Withdrawn/undated applications must remain UNKNOWN, not zero/eligible",
            "Source linked by government portal only; website scrape/crawl beyond this CSV not authorized",
            "Need full delisted and transferred TPEx issuer histories, day-specific security type, OHLCV, sessions and actions",
        ],
        "full_market_backtest_enabled": False, "next_stage_started": False,
        "historical_issuer_membership_verified": False,
        "observed_rows": m.get("rows_observed", 0) if not errors else 0,
    }


def main():
    out = Path("tpex-11394-output")
    out.mkdir(exist_ok=True)
    try:
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("Source manifest not object")
        verdict = evaluate(manifest, out)
    except (OSError, ValueError, TypeError):
        verdict = {"status": "STOP_ERROR", "exit_code": 2,
                   "errors": ["Missing/invalid official data source manifest"],
                   "pending": [], "full_market_backtest_enabled": False}
    (out / "quality_gate.json").write_text(
        json.dumps(verdict, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Licensed TPEx #11394 application source: " + verdict["status"] + "\n")
            for item in verdict["errors"] + verdict["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(verdict, ensure_ascii=False))
    return verdict["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
