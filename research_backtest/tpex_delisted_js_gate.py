"""Fail-closed audit for official TPEx linked JavaScript source inspection."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.tpex_delisted_js_discovery import ASSETS, scan


def evaluate(report, out: Path):
    errors, pending = [], []
    if report.get("schema_version") != 1 or report.get("scope") != "tpex_delisted_page_linked_js_only":
        errors.append("Unexpected source inventory")
    for flag in ("official_query_api_verified", "historical_universe_verified",
                 "point_in_time_verified", "bulk_data_licensed",
                 "real_market_backtest_enabled"):
        if report.get(flag) is not False:
            errors.append(f"Unverified quality flag: {flag}")
    entries = report.get("scripts")
    if not isinstance(entries, list) or len(entries) != len(ASSETS):
        errors.append("Missing or unexpected number of linked official assets")
        entries = []
    for index, (label, url) in enumerate(ASSETS):
        if index >= len(entries) or not isinstance(entries[index], dict):
            errors.append(f"Missing JS source #{index}")
            continue
        item = entries[index]
        if item.get("label") != label or item.get("url") != url:
            errors.append(f"JS asset source identity mismatch #{index}")
            continue
        if item.get("state") != "javascript_observed":
            errors.append(f"JS source unavailable/unexpected schema: {label} ({item.get('state')})")
            continue
        path = out / f"{index:02d}_{label}.js"
        if item.get("raw_file") != path.name or not path.is_file() or path.is_symlink():
            errors.append(f"Missing official original bytes: {label}")
            continue
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != item.get("raw_sha256") or len(raw) != item.get("raw_bytes"):
            errors.append(f"Tampered JS bytes: {label}")
            continue
        try:
            parsed = scan(raw)
            for key in ("state", "cue_count_preview", "cues_unverified_not_approved_routes",
                        "contains_api_pattern", "contains_deListed_action",
                        "route_verified", "historical_rows_verified"):
                if parsed.get(key) != item.get(key):
                    errors.append(f"Derived JS evidence mismatch: {label}/{key}")
        except (UnicodeError, ValueError, TypeError):
            errors.append(f"Unparseable JavaScript: {label}")
    pending.extend([
        "Reconstruct complete official query URL/parameters only from verified page script evidence",
        "Do not fetch unqualified routes, run untrusted JavaScript, or assume OpenAPI is historical",
        "Historical TPEx delisted rows, listing periods, stock categories, PIT and data rights remain unverified",
        "Ordinary-share universe and all-market backtest remain disabled",
    ])
    return {"status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
            "exit_code": 2 if errors else 3, "errors": errors,
            "pending": pending, "checked_assets": len(entries),
            "historical_rows_ingested": 0, "next_stage_started": False}


def main() -> int:
    root = Path("tpex-delisting-js-output")
    root.mkdir(exist_ok=True)
    try:
        report = json.loads((root / "js_manifest.json").read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Missing JSON object")
        result = evaluate(report, root)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2,
                  "errors": ["Missing official JS asset manifest"], "pending": [],
                  "checked_assets": 0, "historical_rows_ingested": 0,
                  "next_stage_started": False}
    (root / "js_quality_gate.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## TPEx source JS qualification: " + result["status"] + "\n\n")
            for item in result["errors"] + result["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
