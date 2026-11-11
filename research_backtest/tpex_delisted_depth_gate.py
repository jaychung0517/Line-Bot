"""Fail-closed integrity and coverage audit for five bounded TPEx page samples."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.tpex_delisted_depth import URL, FORM_BASE, describe, sample_offsets


def evaluate(report: dict, folder: Path) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1
            or report.get("scope") != "five_depth_pages_not_complete_tpex"
            or report.get("official_post_url") != URL):
        errors.append("Wrong official source or research scope")
    for k in ("full_pagination_completed", "historical_membership_verified",
              "issuer_type_verified", "point_in_time_verified",
              "data_license_verified", "real_market_backtest_enabled"):
        if report.get(k) is not False:
            errors.append(f"Unverified or overpromoted research flag {k}")
    total = report.get("report_total_count_unverified")
    try:
        expected = sample_offsets(total)
    except (TypeError, ValueError):
        errors.append("Untrusted or missing full-record metadata")
        expected = ()
    if report.get("planned_offsets") != list(expected):
        errors.append("Bounded page plan mismatch")
    observations = report.get("observations")
    if not isinstance(observations, list) or len(observations) != len(expected):
        errors.append("Not all planned historical depth sample pages arrived")
        observations = []
    for i, offset in enumerate(expected):
        if i >= len(observations) or not isinstance(observations[i], dict):
            errors.append(f"Missing official sampled page #{i}")
            continue
        e = observations[i]
        params = dict(FORM_BASE, date="ALL", **{"paging-offset": str(offset)})
        if (e.get("offset") != offset or e.get("http_method") != "POST"
                or e.get("request_params") != params):
            errors.append(f"Changed original server page request #{i}")
            continue
        if e.get("state") != "page_rows_observed":
            errors.append(f"Missing/empty/unrecognized TPEx historical sample #{i}")
            continue
        path = folder / f"{i:02d}_offset_{offset:05d}.json"
        if e.get("raw_file") != path.name or not path.is_file() or path.is_symlink():
            errors.append(f"Missing raw historical-page evidence #{i}")
            continue
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != e.get("raw_sha256") or len(raw) != e.get("raw_bytes"):
            errors.append(f"Raw historical-page SHA256 mismatch #{i}")
        try:
            derived = describe(raw)
            for key in ("state", "records_on_page", "reported_total_count_unverified",
                        "min_sample_date", "max_sample_date", "dates_iso",
                        "historical_membership_verified"):
                if e.get(key) != derived.get(key):
                    errors.append(f"Official row summary diverges #{i}: {key}")
            if derived["reported_total_count_unverified"] != total:
                errors.append("Official totalCount inconsistent across requested historical pages")
            expected_rows = min(10, total - offset)
            if derived["records_on_page"] != expected_rows:
                errors.append(f"Incomplete official server page #{i}: expected {expected_rows}")
        except (TypeError, ValueError, UnicodeError):
            errors.append(f"Unparseable official historical-page data #{i}")
    pending.extend([
        "A few sampled pages do not establish all 583 (or current reported total) delisting rows",
        "Official year-picker floor and pre-2021/earliest-date coverage still require evidence",
        "Listing/transfer history and identifiers must be reconciled with official trading days and notices",
        "Corporate actions, point-in-time knowledge and allowed long-term storage not verified",
        "No complete backfill, real-market strategy backtest or profitability conclusion is authorized",
    ])
    return {"status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
            "exit_code": 2 if errors else 3, "errors": errors, "pending": pending,
            "checked_pages": len(observations), "next_stage_started": False,
            "historical_universe_verified": False, "real_market_backtest_enabled": False}


def main() -> int:
    folder = Path("tpex-delisted-depth-output")
    folder.mkdir(exist_ok=True)
    try:
        report = json.loads((folder / "depth_manifest.json").read_text(encoding="utf-8"))
        result = evaluate(report, folder)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing/invalid TPEx paginated source manifest"], "pending": [],
                  "next_stage_started": False}
    (folder / "quality_gate.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## TPEx bounded historical depth: " + result["status"] + "\n\n")
            for message in result["errors"] + result["pending"]:
                f.write("- " + message + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
