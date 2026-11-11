"""Fail-closed audit of two government-licensed CURRENT issuer snapshots."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.dual_market_current_identity import FIELDS, compare


def evaluate(data: dict, twse: Path, tpex: Path, out: Path) -> dict:
    errors = []
    if data.get("status") != "CURRENT_SNAPSHOT_REVIEW_ONLY" or data.get("schema_version") != 1:
        errors.append("Invalid or failed current-company evidence reconciliation")
    for flag in ("historical_universe_verified", "same_issuer_verified",
                 "market_transfers_verified", "corporate_actions_verified",
                 "point_in_time_verified", "full_market_backtest_enabled"):
        if data.get(flag) is not False:
            errors.append(f"Unverified market/PIT evidence claim: {flag}")
    if data.get("current_snapshot_only") is not True:
        errors.append("Current snapshot limitation not retained")
    csv_path = out / "review_candidates.csv"
    if not csv_path.is_file() or csv_path.is_symlink():
        errors.append("Missing or symlinked review candidates file")
    else:
        raw = csv_path.read_bytes()
        if (hashlib.sha256(raw).hexdigest() != data.get("review_csv_sha256")
                or len(raw) != data.get("review_csv_bytes")):
            errors.append("Review CSV SHA256/size differs from report")
        try:
            reconstructed = compare(twse, tpex)
            for key, val in reconstructed.items():
                if data.get(key) != val:
                    errors.append(f"Unreproducible cross-market data: {key}")
            with csv_path.open(encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                if tuple(reader.fieldnames or ()) != FIELDS or rows != reconstructed["candidates"]:
                    errors.append("Review candidates differ from verified source data")
        except (OSError, TypeError, ValueError, KeyError):
            errors.append("Failed to independently replay sources")
    return {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": 2 if errors else 3, "errors": errors,
        "pending": [
            "Current TWSE/TPEx market snapshots are not complete historical membership or past PIT data",
            "Same ticker or business registration ID is only an identity-review lead, not proven transfer",
            "Independently verify dated issuer-listing intervals and changes with published notices",
            "Delisted companies, historical suspensions, full-day price availability, and corporate actions remain open",
            "Government #18419 and #25036 licenses do not apply to the restricted TPEx delisting web endpoint",
            "14-day GitHub Artifacts are not independently verified durable backups",
        ],
        "review_candidate_pairs": data.get("counts", {}).get("review_candidate_pairs", 0) if not errors else 0,
        "historical_universe_verified": False,
        "next_stage_started": False,
    }


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--twse", type=Path, required=True)
    p.add_argument("--tpex", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("dual-market-identity-output"))
    args = p.parse_args()
    args.out.mkdir(exist_ok=True)
    try:
        m = json.loads((args.out / "manifest.json").read_text(encoding="utf-8"))
        result = evaluate(m, args.twse, args.tpex, args.out)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing/invalid dual-market identity audit report"],
                  "pending": [], "historical_universe_verified": False,
                  "next_stage_started": False}
    (args.out / "quality_gate.json").write_text(
        json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Current dual-market identity: " + result["status"] + "\n\n")
            for item in result["errors"] + result["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
