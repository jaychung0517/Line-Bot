"""Independent audit of three-artifact retrospective code candidate report."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.retrospective_code_collisions import (
    OUTPUT_FIELDS, reconcile,
)


def evaluate(data: dict, current: Path, twse: Path, tpex: Path, out: Path) -> dict:
    errors = []
    if data.get("schema_version") != 1 or data.get("status") != "RECONCILIATION_REVIEW_ONLY":
        errors.append("Source reconciliation failed or unexpected report format")
    for flag in ("full_market_universe_verified", "point_in_time_membership_verified",
                 "market_transfers_verified", "code_reuse_verified",
                 "historical_tpex_termination_completeness_verified", "next_stage_started"):
        if data.get(flag) is not False:
            errors.append(f"Unverified historical identity flag: {flag}")
    path = out / "identity_review_candidates.csv"
    if not path.is_file() or path.is_symlink():
        errors.append("Missing or symlinked code-candidate evidence")
    else:
        b = path.read_bytes()
        if (hashlib.sha256(b).hexdigest() != data.get("candidates_sha256")
                or len(b) != data.get("candidates_bytes")):
            errors.append("Candidate evidence SHA256/size mismatch")
        try:
            expected = reconcile(current, twse, tpex)
            for key, val in expected.items():
                if data.get(key) != val:
                    errors.append(f"Reconciliation not reproducible: {key}")
            with path.open(newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                records = list(reader)
                if tuple(reader.fieldnames or ()) != OUTPUT_FIELDS or records != expected["candidates"]:
                    errors.append("Code candidate file differs from sources")
        except (OSError, ValueError, TypeError):
            errors.append("Cannot independently revalidate source files and code collisions")
    pending = [
        "Overlapping 4-digit codes are review leads, NEVER proof of the same issuer or market transfer",
        "Current TPEx 897 issuer snapshot is retrospective current-only, not historical PIT membership",
        "TWSE 265 termination records are retrospective; issuer types/listing intervals unresolved",
        "TPEx 43-record nonrandom sample is far smaller than reported 583, and website reuse license is unverified",
        "No pre-event security membership, delisting coverage, corporate-action adjustment or strategy profit is established",
        "Source GitHub Artifacts expire; verified durable cross-run historical evidence backup still pending",
    ]
    return {"status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
            "exit_code": 2 if errors else 3, "errors": errors, "pending": pending,
            "review_candidate_count": data.get("counts", {}).get("code_candidate_total", 0) if not errors else 0,
            "historical_universe_verified": False, "next_stage_started": False}


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--current", type=Path, required=True)
    p.add_argument("--twse", type=Path, required=True)
    p.add_argument("--tpex-sample", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("identity-overlap-output"))
    args = p.parse_args()
    args.out.mkdir(exist_ok=True)
    try:
        report = json.loads((args.out / "reconciliation_manifest.json").read_text(encoding="utf-8"))
        verdict = evaluate(report, args.current, args.twse, args.tpex_sample, args.out)
    except (OSError, ValueError, TypeError):
        verdict = {"status": "STOP_ERROR", "exit_code": 2,
                   "errors": ["Missing/corrupt reconciliation report"], "pending": [],
                   "historical_universe_verified": False, "next_stage_started": False}
    (args.out / "quality_gate.json").write_text(
        json.dumps(verdict, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Historical identity collision evidence: " + verdict["status"] + "\n\n")
            for line in verdict["errors"] + verdict["pending"]:
                f.write("- " + line + "\n")
    print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
    return verdict["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
