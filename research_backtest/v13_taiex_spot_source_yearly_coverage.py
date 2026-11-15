"""Source-only status report for verified-source 5s TAIEX daily-close candidates.

Read a SHA-locked FinMind private TradingDate original and a private Github
collector state checkpoint. This CANNOT prove each historical raw JSON is still
present: each source SHA points to its original archive run. Full official TWSE
day/close comparisons must pass separately before EMA market backtests.
No HTTP, provider API calls, financial indicators or trade simulations.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path

from research_backtest.v13_finmind_free_taiex_2021_2026_resumable_collector import (
    SCHEMA, START, END, CALENDAR_RAW_SHA, calendar_from_verified_zip,
)

YEARS = ("2021", "2022", "2023", "2024", "2025", "2026")
STATE_LABEL = "ORIGINAL_SOURCE_REPLAYED_1330_CANDIDATE_NOT_TWSE_CERTIFIED"


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read_checkpoint_bytes(path: Path) -> bytes:
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None or "state.json" not in z.namelist():
                raise ValueError("Original checkpoint ZIP CRC or state.json missing")
            return z.read("state.json")
    return path.read_bytes()


def audit_checkpoint(calendar_zip: Path, state_file_or_zip: Path):
    """Return source-date rows, per-year coverage, and evidence-grade metadata."""
    days = calendar_from_verified_zip(calendar_zip)
    original = _read_checkpoint_bytes(state_file_or_zip)
    s = json.loads(original)
    if s.get("schema") != SCHEMA or s.get("calendar_sha256") != CALENDAR_RAW_SHA:
        raise ValueError("Wrong issuer/source checkpoint namespace or calendar SHA")
    if s.get("calendar_date_count") != len(days) or             s.get("start") != START or s.get("end") != END or             s.get("pilot_verified") is not True:
        raise ValueError("Source checkpoint dates/pilot mismatch")
    completed = s.get("completed")
    review = s.get("review_required")
    if not isinstance(completed, dict) or not isinstance(review, dict):
        raise ValueError("Expected completed and review dicts")
    expected = set(days)
    if (set(completed) | set(review)) - expected or set(completed) & set(review):
        raise ValueError("Out-of-calendar or conflicting source day state")

    rows = []
    for d in sorted(completed):
        rec = completed[d]
        raw_sha = rec.get("original_raw_sha256")
        src_run = str(rec.get("source_archive_run_id", ""))
        closing_ts = d + " 13:30:00"
        try:
            spot = float(rec["official_133000_close_candidate"])
            count = int(rec["row_count"])
        except (KeyError, TypeError, ValueError, OverflowError) as e:
            raise ValueError("Daily source checkpoint missing price/row count") from e
        if (not math.isfinite(spot) or not 0 < spot < 100000 or
                count < 2 or rec.get("source_day") != d or
                rec.get("last_observed_timestamp") != closing_ts or
                not re.fullmatch(r"[a-f0-9]{64}", str(raw_sha)) or
                not src_run.isdigit()):
            raise ValueError("Daily source does not prove an original 13:30 spot candidate")
        rows.append({
            "source_session_date": d,
            "taiex_1330_close_candidate": format(spot, ".2f"),
            "source_5s_rows": count,
            "original_json_sha256": raw_sha,
            "original_gitHub_run_id": src_run,
            "data_evidence_state": STATE_LABEL,
        })

    n_by_year = Counter(d[:4] for d in completed)
    n_expected = Counter(d[:4] for d in days)
    review_by_year = Counter(d[:4] for d in review)
    missing = [d for d in days if d not in completed and d not in review]
    per_year = [
        {"year": y,
         "expected_vendor_sessions": n_expected[y],
         "raw_1330_candidate_days": n_by_year[y],
         "review_required_days": review_by_year[y],
         "unrequested_dates": n_expected[y] - n_by_year[y] - review_by_year[y],
         "source_collection_pct": round(100*n_by_year[y]/n_expected[y], 2)
         if n_expected[y] else 0.0}
        for y in YEARS
    ]
    report = {
        "schema": "TAIEX_SPOT_PRICE_SOURCE_CANDIDATE_COVERAGE_V1",
        "source": "FinMind Free TaiwanVariousIndicators5Seconds",
        "provenance": {
            "trading_date_original_sha256": CALENDAR_RAW_SHA,
            "checkpoint_original_bytes_sha256": _sha256(original),
            "checkpoint_last_source_run_id": s.get("last_run_id"),
            "source_replay_for_prior_runs_not_performed_by_this_summary": True,
        },
        "source_session_window": [START, END],
        "expected_vendor_sessions": len(days),
        "candidate_days": len(completed),
        "review_required_days": len(review),
        "remaining_unrequested_days": len(missing),
        "missing_days": missing,
        "per_year": per_year,
        "full_TWSE_official_trading_calendar_verified": False,
        "full_TWSE_official_spot_close_crosschecked": False,
        "ready_to_run_M0_M3_market_filter_performance": False,
        "source_qualifier": STATE_LABEL,
    }
    return rows, report


def write_report(calendar_zip: Path, state_file_or_zip: Path, output_dir: Path):
    rows, report = audit_checkpoint(calendar_zip, state_file_or_zip)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "taiex_spot_1330_daily_CANDIDATES_NOT_OFFICIAL.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "source_session_date", "taiex_1330_close_candidate",
            "source_5s_rows", "original_json_sha256",
            "original_gitHub_run_id", "data_evidence_state",
        ])
        w.writeheader()
        w.writerows(rows)
    report["derived_candidate_csv_sha256"] = _sha256(csv_path.read_bytes())
    report_path = output_dir / "taiex_spot_source_yearly_coverage_QA.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                       sort_keys=True)+"\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--calendar-zip", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({
        k: v for k,v in write_report(args.calendar_zip,args.state,args.out).items()
        if k in ("expected_vendor_sessions","candidate_days","review_required_days",
                 "remaining_unrequested_days","per_year",
                 "ready_to_run_M0_M3_market_filter_performance")
    },ensure_ascii=False))


if __name__ == "__main__":
    main()
