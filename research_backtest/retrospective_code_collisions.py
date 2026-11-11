"""Read-only cross-check of three EXISTING immutable GitHub research artifacts.

Sources: licensed/current TPEx issuer snapshot (897 as observed), official TWSE
termination list (265), and a non-random 5-page TPEx termination sample (43).
A matching 4-digit CODE is a review candidate, never a verified same issuer,
market transfer, code reuse, PIT membership, or an actionable signal.

NO NETWORK calls, NO TPEx website retrievals, NO trading/backtesting.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from research_backtest.tpex_delisted_depth import sample_offsets

CURRENT_ID = "43118031373"
TWSE_ID = "43011367739"
TPEX_SAMPLE_ID = "43016895516"
OUTPUT_FIELDS = ("source_pair", "code", "same_issuer_verified",
                 "market_transfer_verified", "code_reuse_verified")


class EvidenceError(ValueError):
    """A source hash/identity/type cannot be verified safely."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path) -> dict:
    if not path.is_file() or path.is_symlink():
        raise EvidenceError(f"Missing or symlinked evidence: {path.name}")
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise EvidenceError(f"Unparseable evidence manifest: {path.name}") from exc
    if not isinstance(result, dict):
        raise EvidenceError(f"Non-object evidence manifest: {path.name}")
    return result


def safe_bytes(path: Path, expected_sha: str, expected_len: int) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise EvidenceError(f"Missing or symlinked official evidence: {path.name}")
    raw = path.read_bytes()
    if (not isinstance(expected_len, int) or isinstance(expected_len, bool)
            or expected_len <= 0 or len(raw) != expected_len
            or sha256(raw) != expected_sha):
        raise EvidenceError(f"Raw source SHA256 or byte-length mismatch: {path.name}")
    return raw


def parse_codes(csv_bytes: bytes, code_col: str, expected_rows: int) -> set[str]:
    try:
        import io
        reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"), newline=""))
        if code_col not in (reader.fieldnames or []):
            raise EvidenceError(f"Required code column absent: {code_col}")
        rows = list(reader)
        if len(rows) != expected_rows or len(rows) < 1:
            raise EvidenceError("Official evidence count changed")
        import re
        codes = [str(r.get(code_col, "")).strip() for r in rows]
        if any(not re.fullmatch(r"\d{3,6}", c) for c in codes):
            raise EvidenceError("Unqualified code in source")
        if len(codes) != len(set(codes)):
            raise EvidenceError("Repeated code in one source snapshot or sample")
        return set(codes)
    except (UnicodeError, TypeError) as exc:
        raise EvidenceError("Unparseable source code CSV") from exc


def read_current(folder: Path) -> tuple[set[str], dict]:
    manifest = load_json(folder / "manifest.json")
    if (manifest.get("schema_version") != 1
            or manifest.get("scope") != "one_licensed_current_tpex_company_csv"
            or manifest.get("portal_dataset_id") != "25036"
            or manifest.get("license_from_dataset_metadata") != "OGDL-Taiwan-1.0"
            or manifest.get("state") != "issuer_snapshot_observed"
            or manifest.get("point_in_time_verified") is not False
            or manifest.get("historical_membership_verified") is not False):
        raise EvidenceError("Current issuer source identity or PIT boundary invalid")
    raw = safe_bytes(folder / "source_current_tpex_issuers.csv",
                     manifest.get("raw_sha256"), manifest.get("raw_bytes"))
    normalized = safe_bytes(folder / "normalized_current_issuers.csv",
                            manifest.get("normalized_sha256"), manifest.get("normalized_bytes"))
    # The raw source is SHA-pinned; the original parser's normalization
    # semantics can additionally be audited separately.
    codes = parse_codes(normalized, "code", manifest.get("record_count"))
    return codes, {"run_id": CURRENT_ID, "count": len(codes), "manifest_sha256": sha256(
        (folder / "manifest.json").read_bytes()), "raw_sha256": sha256(raw),
        "current_snapshot_only": True}


def read_twse(folder: Path) -> tuple[set[str], dict]:
    manifest = load_json(folder / "manifest.json")
    if (manifest.get("schema_version") != 1
            or manifest.get("scope") != "twse_delisting_ex_post_reconnaissance"
            or manifest.get("state") != "observed"
            or manifest.get("pit_entry_safe") is not False
            or manifest.get("historical_membership_verified") is not False):
        raise EvidenceError("TWSE terminated-listing evidence unsafe or unqualified")
    raw = safe_bytes(folder / "raw_twse_delist.html",
                     manifest.get("raw_sha256"), manifest.get("raw_bytes"))
    normalized = safe_bytes(folder / "delisted_observations.csv",
                            manifest.get("csv_sha256"), manifest.get("csv_bytes"))
    codes = parse_codes(normalized, "stock_id", manifest.get("observations"))
    return codes, {"run_id": TWSE_ID, "count": len(codes), "manifest_sha256": sha256(
        (folder / "manifest.json").read_bytes()), "raw_sha256": sha256(raw),
        "retrospective_only": True}


def read_tpex_sample(folder: Path) -> tuple[set[str], dict]:
    manifest = load_json(folder / "depth_manifest.json")
    total = manifest.get("report_total_count_unverified")
    if (manifest.get("schema_version") != 1
            or manifest.get("scope") != "five_depth_pages_not_complete_tpex"
            or manifest.get("full_pagination_completed") is not False
            or manifest.get("historical_membership_verified") is not False
            or manifest.get("point_in_time_verified") is not False
            or manifest.get("planned_offsets") != list(sample_offsets(total))):
        raise EvidenceError("TPEx nonrandom sample or historical coverage flag invalid")
    entries = manifest.get("observations")
    if not isinstance(entries, list) or len(entries) != len(manifest["planned_offsets"]):
        raise EvidenceError("Incomplete TPEx sampled-pages inventory")
    codes, rows = [], 0
    for i, (offset, entry) in enumerate(zip(manifest["planned_offsets"], entries)):
        if not isinstance(entry, dict) or entry.get("offset") != offset:
            raise EvidenceError("Mismatched TPEx page identity")
        if entry.get("state") != "page_rows_observed":
            raise EvidenceError("TPEx source sample page not observed")
        file = f"{i:02d}_offset_{offset:05d}.json"
        if entry.get("raw_file") != file:
            raise EvidenceError("Unexpected TPEx raw artifact filename")
        raw = safe_bytes(folder / file, entry.get("raw_sha256"), entry.get("raw_bytes"))
        try:
            page = json.loads(raw.decode("utf-8-sig"))
            table = page["tables"][0]
            idx = table["fields"].index("股票代號")
            if table.get("totalCount") != total:
                raise EvidenceError("TPEx server total changed across sampled pages")
            data = table["data"]
            if len(data) != entry.get("records_on_page") or len(data) != min(10, total - offset):
                raise EvidenceError("Partial TPEx page or row-count mismatch")
            codes.extend(str(row[idx]).strip() for row in data)
            rows += len(data)
        except (IndexError, KeyError, TypeError, AttributeError, UnicodeError, ValueError) as exc:
            if isinstance(exc, EvidenceError):
                raise
            raise EvidenceError("Unparseable TPEx termination page") from exc
    import re
    if any(not re.fullmatch(r"\d{3,6}", c) for c in codes):
        raise EvidenceError("Unqualified TPEx sample code")
    if len(codes) != len(set(codes)):
        raise EvidenceError("Duplicate code in nonrandom TPEx page sample")
    return set(codes), {"run_id": TPEX_SAMPLE_ID,
        "sampled_rows": rows,
        "source_total_count_unverified": total,
        "manifest_sha256": sha256((folder / "depth_manifest.json").read_bytes()),
        "sample_is_nonrandom": True, "full_delisting_dataset_covered": False}


def reconcile(current: Path, twse: Path, tpex_sample: Path) -> dict:
    c, c_meta = read_current(current)
    w, w_meta = read_twse(twse)
    s, s_meta = read_tpex_sample(tpex_sample)
    pairs = {
        "current_tpex_vs_twse_delisted": c & w,
        "sampled_tpex_delisted_vs_twse_delisted": s & w,
        "sampled_tpex_delisted_vs_current_tpex": s & c,
    }
    candidates = [
        {"source_pair": pair, "code": code, "same_issuer_verified": "False",
         "market_transfer_verified": "False", "code_reuse_verified": "False"}
        for pair, overlap in pairs.items() for code in sorted(overlap)
    ]
    return {
        "schema_version": 1, "status": "RECONCILIATION_REVIEW_ONLY",
        "source_evidence": {"current_tpex": c_meta, "twse_terminated": w_meta,
                            "tpex_terminated_nonrandom_sample": s_meta},
        "counts": {"current_tpex_issuers": len(c), "twse_terminations": len(w),
                   "sampled_tpex_terminations": len(s),
                   "tpex_official_total_unverified": s_meta["source_total_count_unverified"],
                   "code_candidate_counts": {k: len(v) for k, v in pairs.items()},
                   "code_candidate_total": len(candidates)},
        "candidates": candidates,
        "interpretation": "CODE_ONLY_COLLISION_REQUIRES_ISSUER_AND_INTERVAL_EVIDENCE",
        "full_market_universe_verified": False,
        "point_in_time_membership_verified": False,
        "market_transfers_verified": False,
        "code_reuse_verified": False,
        "historical_tpex_termination_completeness_verified": False,
        "next_stage_started": False,
    }


def run(current: Path, twse: Path, tpex_sample: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    try:
        report = reconcile(current, twse, tpex_sample)
        with (out / "identity_review_candidates.csv").open(
                "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
            writer.writeheader()
            writer.writerows(report["candidates"])
        csv_bytes = (out / "identity_review_candidates.csv").read_bytes()
        report["candidates_sha256"] = sha256(csv_bytes)
        report["candidates_bytes"] = len(csv_bytes)
    except (EvidenceError, OSError, TypeError, ValueError) as exc:
        report = {"schema_version": 1, "status": "STOP_ERROR",
                  "error_kind": type(exc).__name__,
                  "error_message": str(exc)[:240],
                  "full_market_universe_verified": False,
                  "point_in_time_membership_verified": False,
                  "next_stage_started": False}
    (out / "reconciliation_manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--current", type=Path, required=True)
    p.add_argument("--twse", type=Path, required=True)
    p.add_argument("--tpex-sample", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("identity-overlap-output"))
    args = p.parse_args()
    report = run(args.current, args.twse, args.tpex_sample, args.out)
    print(json.dumps({"status": report["status"],
                      "counts": report.get("counts"),
                      "error_kind": report.get("error_kind"),
                      "historical_verified": report.get("full_market_universe_verified")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
