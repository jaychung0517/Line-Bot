"""Independent fail-closed candidate halt interval audit; NOT an execution permit."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.ogd48665_halt_pairs import FIELDS, compare


def evaluate(report: dict, halts: Path, current: Path, out: Path) -> dict:
    errors = []
    if report.get("schema_version") != 1 or report.get("status") != "CANDIDATE_PAIRS_ONLY":
        errors.append("Missing/corrupt retrospective candidate-pair evidence")
    for key in ("historical_all_years_verified", "ordinary_equity_verified",
                "point_in_time_verified", "daily_tradability_verified", "real_backtest_enabled"):
        if report.get(key) is not False:
            errors.append(f"Unverified historic/PIT/stock/tradability flag {key}")
    if report.get("halt_end_dates_are_event_observations_only") is not True:
        errors.append("Unverified source dates promoted to market intervals")
    path = out / "candidate_intervals.csv"
    if path.is_symlink() or not path.is_file():
        errors.append("Missing/symlinked candidate CSV")
    else:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != report.get("candidate_csv_sha256") or len(raw) != report.get("candidate_csv_bytes"):
            errors.append("Candidate CSV source hash/size mismatch")
        try:
            independent = compare(halts, current)
            for key, val in independent.items():
                if report.get(key) != val:
                    errors.append(f"Source replay differs: {key}")
            with path.open(encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                data = list(reader)
                if tuple(reader.fieldnames or ()) != FIELDS or data != independent["pairs"]:
                    errors.append("Reconstructed candidate pairs differ from frozen source")
            if any(p.get("point_in_time_verified") != "False"
                   or p.get("market_session_block_verified") != "False"
                   or p.get("ordinary_share_verified") != "False" for p in data):
                errors.append("Illegal promotion of candidate rows to verified tradability")
        except (OSError, ValueError, TypeError, KeyError):
            errors.append("Independent source verification failed")
    return {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": 2 if errors else 3, "errors": errors,
        "pending": [
            "Matched halt/resume records are 2026 retrospectively observed dates, not verified market session closure intervals",
            "Four-digit format is not proof of ordinary stock and current snapshot absence is not proof of delisting",
            "No event publication timestamp or revision trail, so signal-time knowledge is not established",
            "No verified long-term 2006–2026 halt/suspension coverage or all-market trading calendar",
            "No historic issuer membership, independent venue confirmation, price adjustments or full-market PnL",
            "Source Artifacts are only retained 14 days; no independently restored durable backup verified",
        ],
        "source_candidate_pairs": report.get("counts", {}).get("candidate_pairs", 0) if not errors else 0,
        "historical_universe_verified": False, "next_stage_started": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--halts", type=Path, required=True)
    p.add_argument("--current", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("halt-pair-review"))
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        report = json.loads((args.out / "pair_manifest.json").read_text(encoding="utf-8"))
        status = evaluate(report, args.halts, args.current, args.out)
    except (OSError, ValueError, TypeError):
        status = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing/corrupt pair review manifest"],
                  "pending": [], "historical_universe_verified": False, "next_stage_started": False}
    (args.out / "quality_gate.json").write_text(json.dumps(status, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## TPEx 2026 retrospective halt candidate pairs: " + status["status"] + "\n\n")
            for item in status["errors"] + status["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(status, ensure_ascii=False, sort_keys=True))
    return status["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
