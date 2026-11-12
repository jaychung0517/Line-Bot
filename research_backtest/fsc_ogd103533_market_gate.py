"""Independent raw source, normalized CSV and PIT safety replay for #103533."""
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.fsc_ogd103533_market_monthly import (
    DATASET, FIELDS, FLAGS, PORTAL, URL, parse)


def evaluate(m, folder):
    errors = []
    if (m.get("schema_version") != 1 or m.get("dataset_id") != DATASET or
            m.get("portal") != PORTAL or m.get("source_url") != URL or
            m.get("license") != "OGDL-Taiwan-1.0"):
        errors.append("Dataset URL, license or schema identity mismatch")
    for k in FLAGS:
        if m.get(k) is not False:
            errors.append("Fabricated historical evidence flag: " + k)
    if m.get("state") != "market_monthly_count_observed":
        errors.append("Unverified source state: " + str(m.get("state")))
    else:
        raw, norm = Path(folder) / "original.csv", Path(folder) / "normalized.csv"
        for p, name in ((raw, "raw"), (norm, "normalized")):
            if not p.is_file() or p.is_symlink():
                errors.append("Missing/symlinked evidence: " + name)
                continue
            b = p.read_bytes()
            if (len(b) != m.get(name + "_bytes") or
                    hashlib.sha256(b).hexdigest() != m.get(name + "_sha256")):
                errors.append("SHA256 mismatch: " + name)
        if not errors:
            try:
                regenerated = parse(raw.read_bytes())
                rows = regenerated.pop("rows")
                for k, v in regenerated.items():
                    if m.get(k) != v:
                        errors.append("Source reparse mismatch: " + k)
                with norm.open(encoding="utf-8", newline="") as f:
                    r = csv.DictReader(f)
                    actual = list(r)
                expected = [{k: ("" if row[k] is None else str(row[k]))
                             for k in FIELDS} for row in rows]
                if tuple(r.fieldnames or ()) != FIELDS or actual != expected:
                    errors.append("Normalized CSV differs from original source")
            except (OSError, ValueError, TypeError, UnicodeError, KeyError):
                errors.append("Unable to independently replay original")
    return {"status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
            "exit_code": 2 if errors else 3, "errors": errors,
            "pending": [
                "Aggregate company counts never prove historical issuer identities or dates",
                "Missing months are unknown; never infer zero securities",
                "Historical issuer-day member, security type, PIT, calendar, corporate actions and OHLCV unverified",
            ], "observed_months": m.get("observed_months") if not errors else None,
            "next_stage_started": False, "historical_universe_verified": False}


def main():
    p = Path("fsc-103533-output")
    p.mkdir(exist_ok=True)
    try:
        m = json.loads((p / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(m, dict):
            raise ValueError("Bad manifest")
        r = evaluate(m, p)
    except (OSError, TypeError, ValueError):
        r = {"status": "STOP_ERROR", "exit_code": 2,
             "errors": ["Missing source manifest"], "pending": [],
             "next_stage_started": False, "historical_universe_verified": False}
    (p / "quality_gate.json").write_text(
        json.dumps(r, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## FSC #103533 dual-market census: " + r["status"] + "\n")
            for s in r["errors"] + r["pending"]:
                f.write("- " + s + "\n")
    print(json.dumps(r, ensure_ascii=False))
    return r["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
