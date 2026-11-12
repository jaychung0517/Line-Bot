"""Reconcile TWO already archived licensed current-company snapshots, offline only.

A shared code or registration ID is a contemporary identity *lead*, not
proof of historical membership, an exchange transfer, or trade eligibility.
All source artifacts are downloaded by the isolated GitHub workflow only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from research_backtest import tpex_ogd_issuer_gate, twse_ogd_issuer_gate

FIELDS = (
    "twse_code", "tpex_code", "twse_company", "tpex_company",
    "twse_reg_id", "tpex_reg_id", "twse_listed_date_observed",
    "tpex_listed_date_observed", "match_class",
    "same_issuer_verified", "market_transfer_verified", "pit_verified",
)
LICENSED_RUNS = {"TWSE": "43124449227", "TPEX": "43124449233"}
DATASETS = {"TWSE": "18419", "TPEX": "25036"}


class SourceIntegrityError(ValueError):
    pass


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_snapshot(folder: Path, market: str) -> tuple[dict[str, dict], dict]:
    if market not in DATASETS:
        raise SourceIntegrityError("Not an approved licensed government issuer snapshot")
    manifest_path = folder / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise SourceIntegrityError(f"Missing or symlinked {market} manifest")
    try:
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        verdict = (twse_ogd_issuer_gate if market == "TWSE" else
                   tpex_ogd_issuer_gate).evaluate(m, folder)
    except (OSError, ValueError, TypeError) as exc:
        raise SourceIntegrityError(f"Invalid {market} evidence: {type(exc).__name__}") from exc
    if (verdict.get("status") != "STOP_REVIEW_REQUIRED"
            or verdict.get("errors")
            or m.get("portal_dataset_id") != DATASETS[market]
            or m.get("state") != "issuer_snapshot_observed"
            or m.get("point_in_time_verified") is not False
            or m.get("historical_membership_verified") is not False):
        raise SourceIntegrityError(f"{market} source integrity or PIT boundary failed")
    source_path = folder / "normalized_current_issuers.csv"
    if source_path.is_symlink() or not source_path.is_file():
        raise SourceIntegrityError(f"Missing normalized {market} company rows")
    with source_path.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        required = {"market", "code", "company_name", "company_registration_id",
                    "listed_date_observed", "snapshot_only", "point_in_time_verified"}
        if set(rd.fieldnames or []) != required:
            raise SourceIntegrityError(f"Unexpected normalized {market} headers")
        rows = list(rd)
    if len(rows) != m["record_count"]:
        raise SourceIntegrityError(f"{market} issuer row count changed")
    companies = {}
    for entry in rows:
        code = entry["code"]
        if (entry.get("market") != market
                or entry.get("snapshot_only") != "True"
                or entry.get("point_in_time_verified") != "False"
                or not code or code in companies):
            raise SourceIntegrityError(f"{market} reused code or retrospective assertion")
        companies[code] = entry
    return companies, {
        "run_id": LICENSED_RUNS[market], "portal_dataset_id": DATASETS[market],
        "snapshot_only": True, "historical_membership_verified": False,
        "record_count": len(rows), "missing_registration_id": m.get("missing_registration_id"),
        "source_manifest_sha256": file_sha(manifest_path),
        "normalized_sha256": file_sha(source_path),
    }


def compare(twse_dir: Path, tpex_dir: Path) -> dict:
    twse, meta_twse = load_snapshot(twse_dir, "TWSE")
    tpex, meta_tpex = load_snapshot(tpex_dir, "TPEX")
    by_reg_twse = {}
    by_reg_tpex = {}
    for code, entry in twse.items():
        rid = entry["company_registration_id"]
        if rid:
            by_reg_twse.setdefault(rid, []).append(code)
    for code, entry in tpex.items():
        rid = entry["company_registration_id"]
        if rid:
            by_reg_tpex.setdefault(rid, []).append(code)
    ambiguous = {
        "twse_registration_ids_with_multiple_codes": sum(len(v) > 1 for v in by_reg_twse.values()),
        "tpex_registration_ids_with_multiple_codes": sum(len(v) > 1 for v in by_reg_tpex.values()),
    }

    keys = {(code, code) for code in (twse.keys() & tpex.keys())}
    for rid in by_reg_twse.keys() & by_reg_tpex.keys():
        # Even a duplicate registration ID needs a review lead rather than
        # being silently assumed to show one continuous issuer identity.
        for left in by_reg_twse[rid]:
            for right in by_reg_tpex[rid]:
                keys.add((left, right))
    if len(keys) > 10000:
        raise SourceIntegrityError("Too many ambiguous cross-market identities for bounded review")
    candidates = []
    classes = {}
    for left, right in sorted(keys):
        l = twse[left]
        r = tpex[right]
        same_code = left == right
        same_reg = bool(l["company_registration_id"]) and (
            l["company_registration_id"] == r["company_registration_id"])
        kind = ("CODE_AND_REGISTRATION_MATCH" if same_code and same_reg else
                "CODE_MATCH_REGISTRATION_DIFFERS" if same_code else
                "REGISTRATION_MATCH_CODE_DIFFERS")
        classes[kind] = classes.get(kind, 0) + 1
        candidates.append({
            "twse_code": left, "tpex_code": right,
            "twse_company": l["company_name"], "tpex_company": r["company_name"],
            "twse_reg_id": l["company_registration_id"],
            "tpex_reg_id": r["company_registration_id"],
            "twse_listed_date_observed": l["listed_date_observed"],
            "tpex_listed_date_observed": r["listed_date_observed"],
            "match_class": kind, "same_issuer_verified": "False",
            "market_transfer_verified": "False", "pit_verified": "False",
        })
    return {
        "schema_version": 1, "status": "CURRENT_SNAPSHOT_REVIEW_ONLY",
        "sources": {"TWSE": meta_twse, "TPEX": meta_tpex},
        "counts": {
            "current_twse": len(twse), "current_tpex": len(tpex),
            "twse_missing_registration_id": meta_twse["missing_registration_id"],
            "tpex_missing_registration_id": meta_tpex["missing_registration_id"],
            "combined_market_code_rows": len(twse) + len(tpex),
            "same_code_pairs": len(twse.keys() & tpex.keys()),
            "same_registration_id_keys": len(by_reg_twse.keys() & by_reg_tpex.keys()),
            "review_candidate_pairs": len(candidates),
            "candidate_classes": classes,
            "ambiguous_registration_ids_within_market": ambiguous,
        },
        "candidates": candidates,
        "current_snapshot_only": True,
        "historical_universe_verified": False,
        "same_issuer_verified": False,
        "market_transfers_verified": False,
        "corporate_actions_verified": False,
        "point_in_time_verified": False,
        "full_market_backtest_enabled": False,
    }


def run(twse: Path, tpex: Path, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    try:
        report = compare(twse, tpex)
        with (output / "review_candidates.csv").open(
                "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(report["candidates"])
        csv_path = output / "review_candidates.csv"
        report["review_csv_sha256"] = file_sha(csv_path)
        report["review_csv_bytes"] = csv_path.stat().st_size
    except (OSError, ValueError, TypeError, KeyError) as exc:
        report = {"schema_version": 1, "status": "STOP_ERROR",
                  "error_type": type(exc).__name__,
                  "error": str(exc)[:200],
                  "historical_universe_verified": False,
                  "point_in_time_verified": False,
                  "full_market_backtest_enabled": False}
    (output / "manifest.json").write_text(
        json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--twse", type=Path, required=True)
    p.add_argument("--tpex", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("dual-market-identity-output"))
    args = p.parse_args()
    report = run(args.twse, args.tpex, args.out)
    print(json.dumps({"status": report["status"], "counts": report.get("counts"),
                      "error_type": report.get("error_type")},
                     ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
