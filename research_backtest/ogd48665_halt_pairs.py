"""Pair already archived 2026 TPEx halt/resumption evidence offline.

Inputs are immutable GitHub Actions Artifacts:
  - OGD #48665 2026 halt announcements run 43133388999
  - OGD #25036 current issuer snapshot run 43124449233
A candidate interval is not historical tradability, a PIT event, confirmed
ordinary stock, a transfer, a live signal or permission to backtest profits.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
from collections import defaultdict, Counter
from pathlib import Path

from research_backtest.tpex_ogd_halt_gate import evaluate as halt_evaluate
from research_backtest.tpex_ogd_issuer_gate import evaluate as issuer_evaluate

HALT_RUN = "43133388999"
ISSUER_RUN = "43124449233"
FIELDS = (
    "code", "source_record_year", "halt_date_observed", "resume_date_observed",
    "calendar_days_between", "halt_time_uninterpreted", "resume_time_uninterpreted",
    "four_digit_format_candidate", "present_in_current_tpex_snapshot",
    "ordinary_share_verified", "market_session_block_verified", "point_in_time_verified",
)


class EvidenceError(ValueError):
    pass


def _json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise EvidenceError("Missing/symlinked source manifest")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, OSError) as e:
        raise EvidenceError("Unparseable source manifest") from e
    if not isinstance(data, dict):
        raise EvidenceError("Source manifest not an object")
    return data


def _codes_from_issuer(folder: Path) -> tuple[set[str], dict]:
    m = _json(folder / "manifest.json")
    verdict = issuer_evaluate(m, folder)
    if verdict.get("status") != "STOP_REVIEW_REQUIRED" or verdict.get("errors"):
        raise EvidenceError("Current issuer source integrity failed")
    if (m.get("portal_dataset_id") != "25036"
            or m.get("scope") != "one_licensed_current_tpex_company_csv"
            or m.get("historical_membership_verified") is not False
            or m.get("point_in_time_verified") is not False):
        raise EvidenceError("Current-issuer source not approved")
    normalized = folder / "normalized_current_issuers.csv"
    with normalized.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    codes = [row["code"] for row in rows]
    if len(codes) != m.get("record_count") or len(codes) != len(set(codes)):
        raise EvidenceError("Current issuer snapshot duplicated or truncated")
    return set(codes), {"run_id": ISSUER_RUN, "count": len(codes),
                        "manifest_sha256": hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
                        "current_snapshot_only": True}


def _halt_rows(folder: Path) -> tuple[list[dict], dict]:
    m = _json(folder / "manifest.json")
    verdict = halt_evaluate(m, folder)
    if verdict.get("status") != "STOP_REVIEW_REQUIRED" or verdict.get("errors"):
        raise EvidenceError("Halt source original and normalized file integrity failed")
    if (m.get("dataset_id") != "48665"
            or m.get("scope") != "ogd48665_one_halt_announcement_csv"
            or m.get("historical_nontradability_census_verified") is not False
            or m.get("point_in_time_verified") is not False
            or m.get("ordinary_equity_classification_verified") is not False):
        raise EvidenceError("Historic suspension source PIT/stock type wrongly promoted")
    with (folder / "normalized_halt_announcements.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != m.get("row_count"):
        raise EvidenceError("Historical source row count differs")
    if any(row.get("ordinary_equity_type_verified") != "False" for row in rows):
        raise EvidenceError("Ordinary equity classification fabricated")
    return rows, {"run_id": HALT_RUN, "count": len(rows),
                  "manifest_sha256": hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
                  "source_years": m.get("source_year_counts"),
                  "publication_day_verified": False}


def compare(halt_dir: Path, current_dir: Path) -> dict:
    rows, halt_source = _halt_rows(halt_dir)
    current, issuer_source = _codes_from_issuer(current_dir)
    groups = defaultdict(list)
    for row in rows:
        year = row["source_record_year_observed"]
        code = row["code"]
        if not re.fullmatch(r"[0-9A-Z]{4,7}", code) or not re.fullmatch(r"20\d{2}", year):
            raise EvidenceError("Unqualified security-code or record-year format")
        if row.get("announcement_date_observed"):
            raise EvidenceError("Year-only record cannot imply publication-day knowledge")
        groups[(year, code)].append(row)
    pairs = []
    unresolved = []
    duration_hist = Counter()
    for (year, code), chunk in sorted(groups.items()):
        starts = [r for r in chunk if r.get("halt_date_observed")]
        ends = [r for r in chunk if r.get("resume_date_observed")]
        if (len(starts) != 1 or len(ends) != 1 or
                any(r.get("halt_date_observed") and r.get("resume_date_observed") for r in chunk)):
            unresolved.append({"source_year": year, "code": code, "reason": "ambiguous_event_count"})
            continue
        try:
            a = dt.date.fromisoformat(starts[0]["halt_date_observed"])
            b = dt.date.fromisoformat(ends[0]["resume_date_observed"])
        except ValueError as e:
            raise EvidenceError("Invalid source day in supposedly qualified rows") from e
        if a > b:
            unresolved.append({"source_year": year, "code": code, "reason": "resume_before_halt"})
            continue
        if a.year != int(year):
            unresolved.append({"source_year": year, "code": code, "reason": "source_year_and_halt_date_disagree"})
            continue
        days = (b - a).days
        duration_hist[str(days)] += 1
        is_four = bool(re.fullmatch(r"\d{4}", code))
        pairs.append({
            "code": code, "source_record_year": year,
            "halt_date_observed": a.isoformat(),
            "resume_date_observed": b.isoformat(),
            "calendar_days_between": str(days),
            "halt_time_uninterpreted": starts[0]["halt_time_uninterpreted"],
            "resume_time_uninterpreted": ends[0]["resume_time_uninterpreted"],
            "four_digit_format_candidate": str(is_four),
            "present_in_current_tpex_snapshot": str(code in current),
            "ordinary_share_verified": "False",
            "market_session_block_verified": "False",
            "point_in_time_verified": "False",
        })
    four_codes = {p["code"] for p in pairs if p["four_digit_format_candidate"] == "True"}
    matched = {p["code"] for p in pairs if p["four_digit_format_candidate"] == "True"
               and p["present_in_current_tpex_snapshot"] == "True"}
    return {
        "schema_version": 1, "status": "CANDIDATE_PAIRS_ONLY",
        "source_runs": {"halt": halt_source, "current_tpex": issuer_source},
        "counts": {
            "source_rows": len(rows),
            "source_security_code_groups": len(groups),
            "candidate_pairs": len(pairs), "unresolved_groups": len(unresolved),
            "four_digit_format_codes": len(four_codes),
            "four_digit_current_snapshot_matches": len(matched),
            "four_digit_absent_from_current_snapshot": len(four_codes - matched),
            "all_code_current_snapshot_matches": sum(p["present_in_current_tpex_snapshot"] == "True" for p in pairs),
            "calendar_day_interval_distribution": dict(sorted(duration_hist.items(), key=lambda item: int(item[0]))),
        },
        "unresolved": unresolved, "pairs": pairs,
        "source_is_2026_only": halt_source["source_years"] == {"2026": len(rows)},
        "halt_end_dates_are_event_observations_only": True,
        "historical_all_years_verified": False,
        "ordinary_equity_verified": False,
        "point_in_time_verified": False,
        "daily_tradability_verified": False,
        "real_backtest_enabled": False,
    }


def run(halt_dir: Path, current_dir: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    try:
        report = compare(halt_dir, current_dir)
        with (out / "candidate_intervals.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(report["pairs"])
        b = (out / "candidate_intervals.csv").read_bytes()
        report["candidate_csv_sha256"] = hashlib.sha256(b).hexdigest()
        report["candidate_csv_bytes"] = len(b)
    except (EvidenceError, OSError, ValueError, TypeError, KeyError) as e:
        report = {"schema_version": 1, "status": "STOP_ERROR",
                  "error_type": type(e).__name__, "error_message": str(e)[:200],
                  "real_backtest_enabled": False,
                  "point_in_time_verified": False}
    (out / "pair_manifest.json").write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--halts", type=Path, required=True)
    p.add_argument("--current", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("halt-pair-review"))
    args = p.parse_args()
    report = run(args.halts, args.current, args.out)
    print(json.dumps({"status": report["status"], "counts": report.get("counts"),
                      "error": report.get("error_message")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
