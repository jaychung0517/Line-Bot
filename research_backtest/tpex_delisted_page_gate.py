"""Fail-closed TPEx official terminated-listing *page* evidence gate."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from research_backtest.tpex_delisted_page_probe import OFFICIAL_PAGE, summarize


def evaluate(report: dict, out: Path) -> dict:
    errors, pending = [], []
    if (report.get("schema_version") != 1
            or report.get("scope") != "tpex_delisted_public_query_page_only"
            or report.get("official_url") != OFFICIAL_PAGE):
        errors.append("Official TPEx source identity or schema mismatch")
    for flag in ("historic_otc_universe_verified", "p_it_verified",
                 "license_to_bulk_retain_verified", "real_market_backtest_enabled"):
        if report.get(flag) is not False:
            errors.append(f"Unverified quality assertion: {flag}")
    state = report.get("state")
    if state != "official_query_page_observed":
        errors.append(f"TPEx public page not qualified: {state}")
    else:
        path = out / "tpex_delisted_page.html"
        if path.is_symlink() or not path.is_file():
            errors.append("Missing or symlinked original TPEx HTML evidence")
        else:
            raw = path.read_bytes()
            if (hashlib.sha256(raw).hexdigest() != report.get("raw_sha256")
                    or len(raw) != report.get("raw_bytes")):
                errors.append("TPEx original HTML source hash/size mismatch")
            try:
                parsed = summarize(raw)
                for key in ("state", "forms", "script_srcs",
                            "action_hints_not_approved_endpoints",
                            "historical_rows_verified",
                            "dynamic_query_api_verified",
                            "historical_coverage_verified"):
                    if parsed.get(key) != report.get(key):
                        errors.append(f"TPEx stored page summary differs: {key}")
            except (ValueError, UnicodeError, TypeError):
                errors.append("TPEx source page cannot be re-parsed")
    pending.extend([
        "Official page is a query UI, not yet a verified source of historical delisting rows",
        "Identify actual on-page official data query mechanism before any additional requests",
        "Confirm historical OTC delisting codes, dates, reasons, stock types and transfer cases",
        "Crosscheck official stock-event notices and listing intervals without lookahead",
        "Coverage across 2006–2026, data retention/license and external provider checks remain unverified",
    ])
    status = "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED"
    return {"status": status, "exit_code": 2 if errors else 3, "errors": errors,
            "pending": pending, "next_stage_started": False,
            "data_rows_ingested": 0, "full_market_backtest_enabled": False}


def main() -> int:
    out = Path("tpex-delisting-page-output")
    out.mkdir(exist_ok=True)
    try:
        report = json.loads((out / "quality_report.json").read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("Invalid report object")
        result = evaluate(report, out)
    except (OSError, ValueError, TypeError):
        result = {"status": "STOP_ERROR", "exit_code": 2, "errors": ["Missing/invalid TPEx report"],
                  "pending": [], "next_stage_started": False}
    (out / "quality_gate.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## TPEx delisted page qualification: " + result["status"] + "\n\n")
            for item in result["errors"] + result["pending"]:
                f.write("- " + item + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
