"""Audit historical whole-market source snapshots; refuse unsupported scale."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.bulk_daily_discovery import SAMPLES, url_for


def evaluate(report: dict, root: Path, *, samples=SAMPLES) -> dict:
    errors, pending = [], []
    if report.get("schema_version") != 1 or report.get("scope") != "bounded_daily_bulk_schema_discovery":
        errors.append("Unexpected bulk-day report identity")
    if any(report.get(k) is not False for k in
           ("stock_type_verified", "historical_membership_verified",
            "point_in_time_verified", "full_market_backtest_enabled")):
        errors.append("Market-wide research guards unexpectedly enabled")
    entries = report.get("sources")
    if not isinstance(entries, list) or len(entries) != len(samples):
        errors.append("Incomplete or modified historical market-day inventory")
        entries = []
    for index, (market, day, ticker) in enumerate(samples):
        if index >= len(entries) or not isinstance(entries[index], dict):
            errors.append(f"Missing record #{index}")
            continue
        e = entries[index]
        if tuple(e.get(k) for k in ("market", "day", "target", "url")) != (
                market, day, ticker, url_for(market, day)):
            errors.append(f"Source/date/target changed for record #{index}")
            continue
        if e.get("state") in ("request_failed", "schema_failed", "schema_unconfirmed"):
            errors.append(f"{market}/{day}: {e.get('state')} [{e.get('error_type', '')}]")
            continue
        if e.get("state") != "observed":
            pending.append(f"{market}/{day}: no verified published data")
            continue
        name = f"raw/{index:02d}_{market}_{day}.json"
        file = root / name
        if not file.is_file() or file.is_symlink() or e.get("file") != name:
            errors.append(f"Missing raw official market-day response {market}/{day}")
            continue
        raw = file.read_bytes()
        if (hashlib.sha256(raw).hexdigest() != e.get("sha256")
                or len(raw) != e.get("bytes")):
            errors.append(f"Official market-day response hash/size mismatch: {market}/{day}")
        table = e.get("price_table")
        if not isinstance(table, dict) or not isinstance(table.get("rows"), int) or table["rows"] < 1:
            errors.append(f"No usable official whole-market price table for {market}/{day}")
        elif table.get("target_present") is not True:
            pending.append(f"{ticker} not found in {market}/{day}: listing/identity review required")
        if isinstance(table, dict) and not 1 <= table.get("four_digit_codes", 0) <= 5000:
            pending.append(f"{market}/{day}: no plausible ordinary-share code set established")
    pending.extend([
        "Market-wide rows include products other than ordinary stocks; historical security typing required",
        "Historical delisting and stock-code reuse must be independently reconciled",
        "Missing sessions and instrument trading halts need official per-day cross-check",
        "Ex-dividend, capital reduction, splitting and price adjustment evidence pending",
        "Whole-market daily coverage across all years, PIT, data usage license and retention unresolved",
        "No unattended whole-market archive or long-term resume/storage configured",
    ])
    status, code = ("STOP_ERROR", 2) if errors else ("STOP_REVIEW_REQUIRED", 3)
    return {"status": status, "exit_code": code, "errors": errors, "pending": pending,
            "checked_days": len(entries), "next_stage_started": False,
            "production_untouched": True}


def main() -> int:
    root = Path("bulk-day-output")
    root.mkdir(exist_ok=True)
    try:
        report = json.loads((root / "bulk_daily_manifest.json").read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Missing JSON object report")
        verdict = evaluate(report, root)
    except (OSError, ValueError, TypeError):
        verdict = {"status": "STOP_ERROR", "exit_code": 2,
                   "errors": ["Bulk-day manifest missing or invalid"],
                   "pending": [], "checked_days": 0, "next_stage_started": False}
    (root / "bulk_daily_gate.json").write_text(
        json.dumps(verdict, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write("## Official dated whole-market exploration: " + verdict["status"] + "\n\n")
            file.write("No market-wide backtest or portfolio trading launched.\n")
            for line in verdict["errors"] + verdict["pending"]:
                file.write("- " + line + "\n")
    print(json.dumps(verdict, ensure_ascii=False, sort_keys=True))
    return verdict["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
