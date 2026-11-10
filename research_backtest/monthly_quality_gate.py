"""Fail-closed gate for bounded TWSE/TPEx historical monthly samples."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.monthly_history import SAMPLES, FIELDS, url_for


def evaluate(report: dict, output: Path, *, samples=SAMPLES) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1
            or report.get("scope") != "bounded_monthly_official_probe"
            or report.get("next_stage_started") is not False
            or report.get("download_policy") != "no_implicit_market_wide_scaling"):
        errors.append("Unexpected research scope or unsupported next-stage permissions")
    if any(report.get(key) is not False for key in (
            "point_in_time_verified", "corporate_action_adjusted", "historical_universe_verified")):
        errors.append("Unreviewed history/PIT/corporate-action flags")
    entries = report.get("samples")
    if not isinstance(entries, list) or len(entries) != len(samples):
        errors.append("Incomplete or changed monthly probe inventory")
        entries = []
    for i, (market, stock, month) in enumerate(samples):
        if i >= len(entries) or not isinstance(entries[i], dict):
            errors.append(f"Sample #{i} missing")
            continue
        entry = entries[i]
        expected = (market, stock, month, url_for(market, stock, month))
        if tuple(entry.get(k) for k in ("market", "stock_id", "month", "url")) != expected:
            errors.append(f"Sample #{i} has mismatching source/identity")
            continue
        if entry.get("state") in ("request_failed", "validation_failed"):
            errors.append(f"{market}/{stock}/{month}: {entry.get('state')} [{entry.get('error_type')}]")
            continue
        if entry.get("state") not in ("observed", "not_available_unverified"):
            errors.append(f"{market}/{stock}/{month}: unknown data status")
            continue
        stem = f"{i:02d}_{market}_{stock}_{month}"
        raw_path = output / "raw" / (stem + ".json")
        if (not raw_path.is_file() or raw_path.is_symlink()
                or entry.get("raw_path") != f"raw/{stem}.json"):
            errors.append(f"{stem}: raw response missing")
            continue
        body = raw_path.read_bytes()
        if entry.get("raw_sha256") != hashlib.sha256(body).hexdigest() or entry.get("raw_bytes") != len(body):
            errors.append(f"{stem}: raw integrity mismatch")
        if not isinstance(entry.get("invalid_rows"), int) or entry["invalid_rows"] < 0:
            errors.append(f"{stem}: invalid row count missing")
        elif entry["invalid_rows"]:
            pending.append(f"{stem}: {entry['invalid_rows']} excluded/invalid bars require official explanation")
        if entry["state"] == "not_available_unverified":
            pending.append(f"{stem}: empty or unavailable sample; listing status unverified")
            continue
        csv_path = output / "bars" / (stem + ".csv")
        if (not csv_path.is_file() or csv_path.is_symlink()
                or entry.get("csv_path") != f"bars/{stem}.csv"):
            errors.append(f"{stem}: normalized CSV missing")
            continue
        if entry.get("csv_sha256") != hashlib.sha256(csv_path.read_bytes()).hexdigest():
            errors.append(f"{stem}: normalized CSV integrity mismatch")
        try:
            with csv_path.open(newline="", encoding="utf-8") as file:
                reader = csv.DictReader(file)
                rows = list(reader)
                if tuple(reader.fieldnames or ()) != FIELDS:
                    errors.append(f"{stem}: normalized schema mismatch")
            if len(rows) != entry.get("valid_bars") or not rows:
                errors.append(f"{stem}: normalized sample row count mismatch/empty")
            dates = [row["date"] for row in rows]
            if dates != sorted(set(dates)) or any(not day.startswith(month) for day in dates):
                errors.append(f"{stem}: dates duplicated, unsorted or outside requested month")
            if any(row["stock_id"] != stock or row["market"] != market for row in rows):
                errors.append(f"{stem}: market or stock labels mismatch")
        except (OSError, ValueError, TypeError, KeyError):
            errors.append(f"{stem}: normalized file parse failed")
    # Sample data cannot itself establish full-market historical quality.
    pending.extend([
        "Official historical listed/delisted ordinary-stock membership and code reuse unverified",
        "Market-wide TWSE/TPEx trading sessions and instrument suspensions unverified",
        "Cash/stock dividends, capital reduction and other price adjustments unverified",
        "Point-in-time availability and vendor licensing/retention not established",
        "Independent provider comparison and a market-year coverage denominator missing",
        "2010 TWSE monthly endpoint cannot establish a full 2006–2026 price history",
        "Large-scale download/shard resume and portfolio backtest are not enabled",
    ])
    if errors:
        status, code = "STOP_ERROR", 2
    else:
        status, code = "STOP_REVIEW_REQUIRED", 3
    return {"status": status, "exit_code": code, "errors": errors, "pending": pending,
            "checked_months": len(entries), "next_stage_started": False,
            "trading_enabled": False}


def main() -> int:
    output = Path("monthly-history-output")
    output.mkdir(exist_ok=True)
    try:
        report = json.loads((output / "monthly_manifest.json").read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Unexpected manifest type")
        result = evaluate(report, output)
    except (OSError, TypeError, ValueError, KeyError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing or unreadable monthly history manifest"],
                  "pending": [], "checked_months": 0, "next_stage_started": False}
    (output / "monthly_quality_result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write("## TWSE/TPEx official monthly history: " + result["status"] + "\n\n")
            file.write(f"{result['checked_months']} sample stock-month requests; no real-market backtest launched.\n\n")
            for issue in result["errors"] + result["pending"]:
                file.write("- " + issue + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
