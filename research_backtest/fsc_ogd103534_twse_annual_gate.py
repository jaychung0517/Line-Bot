"""Independent hash/normalization replay; aggregate data never opens real backtest."""
import csv
import hashlib
import json
import os
import sys
from pathlib import Path
from research_backtest.fsc_ogd103534_twse_annual import parse, URL, PORTAL, NORM


def evaluate(m, folder):
    errors = []
    if (m.get("schema_version") != 1 or m.get("dataset_id") != "103534"
            or m.get("official_url") != URL or m.get("portal") != PORTAL
            or m.get("license") != "OGDL-Taiwan-1.0"):
        errors.append("Official source identity/license mismatch")
    for k in ("issuer_history_verified", "pit_verified",
              "common_share_type_verified", "full_backtest_enabled"):
        if m.get(k) is not False:
            errors.append("Unverified claim: " + k)
    if m.get("state") != "annual_aggregate_observed":
        errors.append("Source not qualified: " + str(m.get("state")))
    else:
        raw, norm = Path(folder) / "original.csv", Path(folder) / "normalized.csv"
        for file, prefix in ((raw, "raw"), (norm, "normalized")):
            if file.is_symlink() or not file.is_file():
                errors.append("Missing/symlinked source: " + prefix)
                continue
            data = file.read_bytes()
            if (len(data) != m.get(prefix + "_bytes") or
                    hashlib.sha256(data).hexdigest() != m.get(prefix + "_sha256")):
                errors.append("Invalid SHA256: " + prefix)
        if not errors:
            try:
                other = parse(raw.read_bytes())
                rows = other.pop("rows")
                for k, v in other.items():
                    if m.get(k) != v:
                        errors.append("Original replay mismatch: " + k)
                with norm.open(encoding="utf-8", newline="") as f:
                    reader = csv.DictReader(f)
                    actual = list(reader)
                    wanted = [{k: "" if row[k] is None else str(row[k]) for k in NORM}
                              for row in rows]
                    if tuple(reader.fieldnames or []) != NORM or actual != wanted:
                        errors.append("Normalized output is not source reproducible")
            except (OSError, ValueError, UnicodeError, KeyError, TypeError):
                errors.append("Reparse failed")
    pending = [
        "Annual totals are not issuer identities, as-of dates, stock-type or daily OHLCV",
        "Missing years and null counts are unknown, not zero",
        "Need both markets: issuer listing/delisting history, PIT, sessions, actions and durable archive",
    ]
    if m.get("state") == "annual_aggregate_observed":
        pending += ["Missing target years: " + repr(m.get("missing_target_2006_2025")),
                    "Unknown termination counts: " + repr(m.get("unknown_exit_count_years"))]
    return {"status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
            "exit_code": 2 if errors else 3, "errors": errors, "pending": pending,
            "observed_years": m.get("observed_years") if not errors else None,
            "historical_universe_verified": False, "next_stage_started": False}


def main():
    folder = Path("fsc-103534-output")
    folder.mkdir(exist_ok=True)
    try:
        m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(m, dict):
            raise ValueError("Invalid manifest")
        result = evaluate(m, folder)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2, "errors": ["Missing source manifest"],
                  "pending": [], "historical_universe_verified": False,
                  "next_stage_started": False}
    (folder / "quality_gate.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## FSC OGD 103534 annual TWSE census: " + result["status"] + "\n")
            for item in result["errors"] + result["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(result, ensure_ascii=False))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
