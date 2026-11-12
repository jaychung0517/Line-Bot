"""Independent source replay and strict fail-closed classification of OGD #11542."""
from __future__ import annotations
import csv
import hashlib
import json
import os
import sys
from pathlib import Path
from research_backtest.twse_ogd11542_listings import FIELDS, FLAGS, PORTAL, URL, parse


def evaluate(m, out):
    errors = []
    if (m.get("schema_version") != 1 or m.get("source_dataset") != "11542"
            or m.get("license") != "OGDL-Taiwan-1.0"
            or m.get("portal") != PORTAL or m.get("source_url") != URL):
        errors.append("Unexpected government source identity/license")
    for k in FLAGS:
        if m.get(k) is not False:
            errors.append("Unsupported PIT/common-share/history claim: " + k)
    if m.get("state") != "recent_listings_observed":
        errors.append("Listing source not qualified: " + str(m.get("state")))
    else:
        paths = [(Path(out) / "original.csv", "original"), (Path(out) / "normalized.csv", "normalized")]
        for p, prefix in paths:
            if p.is_symlink() or not p.is_file():
                errors.append("Missing or symlinked " + prefix + " source")
                continue
            data = p.read_bytes()
            if (len(data) != m.get(prefix + "_bytes") or
                    hashlib.sha256(data).hexdigest() != m.get(prefix + "_sha256")):
                errors.append("Mismatched " + prefix + " SHA256/size")
        if not errors:
            try:
                original = parse(paths[0][0].read_bytes())
                rows = original.pop("rows")
                for key, val in original.items():
                    if m.get(key) != val:
                        errors.append("Original replay mismatch: " + key)
                with paths[1][0].open(encoding="utf-8", newline="") as f:
                    rd = csv.DictReader(f)
                    actual = list(rd)
                wanted = [{k: ("False" if row[k] is False else
                               "" if row[k] is None else str(row[k])) for k in FIELDS}
                          for row in rows]
                if tuple(rd.fieldnames or ()) != FIELDS or actual != wanted:
                    errors.append("Normalized CSV not reproducible from original")
            except (ValueError, OSError, KeyError, UnicodeError, TypeError):
                errors.append("Could not independently reconstruct source")
    return {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": 2 if errors else 3, "errors": errors,
        "pending": [
            "Recent listing entries cannot establish all 2006-2025 historical issuer arrivals",
            "Source-reported listing date is retrospective and not a proven first tradable session",
            "No delisting end interval, transfer from TPEx, code-reuse or issuer identity assurance",
            "As-of source publication, security type, trading sessions and price completeness NOT_VERIFIED",
            "Do not combine the source with historic daily prices or infer missing companies silently",
        ],
        "observations": m.get("observations") if not errors else 0,
        "historical_universe_verified": False, "full_market_backtest_enabled": False,
        "next_stage_started": False,
    }


def main():
    out = Path("twse-ogd11542-output")
    out.mkdir(exist_ok=True)
    try:
        m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(m, dict):
            raise ValueError("Invalid manifest")
        v = evaluate(m, out)
    except (OSError, ValueError, TypeError):
        v = {"status": "STOP_ERROR", "exit_code": 2,
             "errors": ["Missing listing source manifest"], "pending": [],
             "historical_universe_verified": False, "next_stage_started": False}
    (out / "quality_gate.json").write_text(
        json.dumps(v, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## TWSE licensed OGD 11542 recent listing source: " + v["status"] + "\n")
            for item in v["errors"] + v["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(v, ensure_ascii=False))
    return v["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
