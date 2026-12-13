"""Offline checkpoint decision for the scheduled V1.3 historical collectors."""
import json
from pathlib import Path
import re
import sys

from research_backtest import p0_finmind_free_year1_hourly_collector as stock
from research_backtest import v13_finmind_free_stock_2016_source_extension as stock2016
from research_backtest import v13_finmind_free_taiex_2016_2021_source_pilot as earlier_index
from research_backtest import v13_finmind_free_taiex_2021_2026_resumable_collector as index

STOCK_STATES = {"ORIGINAL_SOURCE_REPLAYED", "SOURCE_REVIEW_REQUIRED"}
HOURLY_SOURCE_BUDGET = 550
INDEX_BATCH_CAP = 137


def source_batch_caps(stock_pending, index_pending, index_remaining):
    index_calls = min(INDEX_BATCH_CAP, index_remaining) if index_pending else 0
    # Keep the market share reserved until the next checkpoint confirms
    # that its final batch was fully collected.
    stock_calls = HOURLY_SOURCE_BUDGET - (INDEX_BATCH_CAP if index_pending else 0)
    return stock_calls if stock_pending else 0, index_calls


def plan(stock_zip, info_zip, calendar_zip, index_zip):
    codes, provenance = stock.seeds(info_zip, calendar_zip)
    with stock2016.stock_2016_window():
        state = stock.restore_state(stock_zip, codes, provenance) if stock_zip else stock.new_state(codes, provenance)
    if (not codes or state.get("requested_start") != stock2016.START
            or state.get("requested_end") != stock2016.END):
        raise ValueError("Invalid 2016 stock scope")

    with earlier_index.isolated_earlier_index_window():
        days = index.calendar_from_verified_zip(calendar_zip)
        market = index.prior_state(index_zip, days)
    if (not days or not set(earlier_index.PILOT_DATES) <= set(days)
            or market.get("not_official_spot_historical_full_certification") is not True
            or market.get("pilot_verified") is not all(day in market["completed"] for day in earlier_index.PILOT_DATES)):
        raise ValueError("Invalid older index calendar or pilot state")

    for rows, sha_key in ((market["completed"], "original_raw_sha256"),
                          (market["review_required"], "raw_sha256")):
        if not isinstance(rows, dict) or any(
            not re.fullmatch("[a-f0-9]{64}", str(row.get(sha_key, "")))
            or not re.fullmatch("[0-9]+", str(row.get("source_archive_run_id", "")))
            for row in rows.values()
        ):
            raise ValueError("Invalid older index response provenance")

    completed_stock = state["completed"]
    stock_review = sum(row["state"] == "SOURCE_REVIEW_REQUIRED" for row in completed_stock.values())
    if any(row["state"] not in STOCK_STATES for row in completed_stock.values()):
        raise ValueError("Invalid stock source status")
    stock_remaining = len(codes) - len(completed_stock)
    index_remaining = len(days) - len(market["completed"]) - len(market["review_required"])
    pilot_blocked = bool(set(earlier_index.PILOT_DATES) & market["review_required"].keys())
    return {
        "stock_remaining_unrequested": stock_remaining,
        "stock_source_review_required": stock_review,
        "index_remaining_unrequested": index_remaining,
        "index_source_review_required": len(market["review_required"]),
        "index_pilot_blocked": pilot_blocked,
        "formal_backtest_allowed": False,
    }


def main():
    stage = sys.argv[1]
    if stage not in {"2017-19", "2016"}:
        raise ValueError("Unknown stock source window")
    stock_zip = Path("previous_2016_stock.zip")
    report = plan(
        stock_zip if stock_zip.exists() else None,
        Path("prior_finmind_info.zip"), Path("prior_finmind_other.zip"),
        Path("previous_2016_21_index.zip"),
    )
    stock_pending = stage == "2017-19" or report["stock_remaining_unrequested"] > 0
    index_pending = report["index_remaining_unrequested"] > 0 and not report["index_pilot_blocked"]
    if not stock_pending and not index_pending:
        report["phase"] = ("SOURCE_REVIEW_BLOCKED" if report["index_pilot_blocked"]
                           else "SOURCE_CENSUS_EXHAUSTED_AUDIT_REQUIRED")
    else:
        report["phase"] = "SOURCE_COLLECTION"
    stock_calls, index_calls = source_batch_caps(
        stock_pending, index_pending, report["index_remaining_unrequested"])
    report.update(stock_request_cap=stock_calls, index_request_cap=index_calls)
    print(json.dumps(report, sort_keys=True), file=sys.stderr)
    print(f"stock_calls={stock_calls}")
    print(f"index_calls={index_calls}")
    print(f"stock={str(stock_pending).lower()}")
    print(f"index={str(index_pending).lower()}")


if __name__ == "__main__":
    main()
