"""Fugle historical day-candle candidate source: OFFLINE admission preflight only.

This module never sends HTTP or reads API keys. It verifies the published
API schema on synthetic inputs, plans bounded windows, reports explicit
source-licensing/PIT/volume-definition gaps and refuses to authorize a
market-wide backtest without independent evidence.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path

SCHEMA = "FUGLE_HISTORICAL_CANDLES_OFFLINE_SOURCE_ADMISSION_V1"
ENDPOINT_DOCS = "https://developer.fugle.tw/docs/data/http-api/historical/candles/"
PRICING_DOCS = "https://developer.fugle.tw/docs/pricing/"
TERMS_DOCS = "https://developer.fugle.tw/docs/data/intro/"
API_DOCS = "https://developer.fugle.tw/docs/data/http-api/getting-started/"
RESEARCH_START = "2017-05-15"
RESEARCH_END = "2026-11-12"
EARLIEST_DOCUMENTED_EQUITY_DAY = "2010-01-01"  # year only documented; NOT proven first actual row
MAX_CHUNK_INCLUSIVE_DAYS = 300
FUGLE_FREE_DOCUMENTED_HISTORY_RATE_PER_MINUTE = 60
FUGLE_ONLINE_MARKET_REQUESTS_IN_THIS_STAGE = 0
UNVERIFIED_GATES = (
    "license_bulk_download_and_durable_storage",
    "full_historical_delisted_and_code_reuse_issuer_pit_universe",
    "independent_venue_open_close_and_stock_halts",
    "corporate_action_event_knowledge_time_and_adjustments",
    "market_order_fill_limit_and_transaction_cost_proof",
    "full_market_OOS_after_cost_pattern_profitability",
)


def sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def canonical(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":")) + "\n").encode("utf-8")


def validate_symbol(symbol: str) -> str:
    # Even a four digit numeric code does NOT certify historic ordinary-share
    # issuer identity; this only rejects caller injection and ETF-like 00 code.
    if (not isinstance(symbol, str) or
        re.fullmatch(r"[1-9][0-9]{3}", symbol, flags=re.ASCII) is None):
        raise ValueError("Only a four-digit numeric research candidate symbol is accepted")
    return symbol


def strict_date(value: str) -> dt.date:
    if not isinstance(value, str):
        raise ValueError("Expected ISO calendar day")
    result = dt.date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("Expected canonical YYYY-MM-DD")
    return result


def plan_windows(symbol: str, start: str, end: str) -> list[dict]:
    validate_symbol(symbol)
    first, last = strict_date(start), strict_date(end)
    if first > last or first < strict_date(EARLIEST_DOCUMENTED_EQUITY_DAY):
        raise ValueError("Reversed or before documented source year")
    if last > strict_date(RESEARCH_END):
        raise ValueError("This frozen research preflight must not extend to unknown future dates")
    result = []
    current = first
    while current <= last:
        terminal = min(last, current + dt.timedelta(days=MAX_CHUNK_INCLUSIVE_DAYS - 1))
        result.append({
            "symbol": symbol,
            "from": current.isoformat(),
            "to": terminal.isoformat(),
            "timeframe": "D",
            "fields": "open,high,low,close,volume,turnover,change",
            "adjusted": "false",
            "sort": "asc",
        })
        current = terminal + dt.timedelta(days=1)
    if not result or result[0]["from"] != start or result[-1]["to"] != end:
        raise ValueError("Bounded request date coverage missing")
    for a, b in zip(result, result[1:]):
        if strict_date(a["to"]) + dt.timedelta(days=1) != strict_date(b["from"]):
            raise ValueError("Uncovered/overlapping request segment")
    return result


def validate_synthetic_response(payload: dict, symbol: str, start: str, end: str,
                                *, adjusted: bool = False) -> dict:
    """Validate provider shape without treating it as an issuer PIT registry.

    This accepts ONLY a hypothetical in-memory dict; the caller must separately
    prove source rights before any real provider records could be ingested.
    """
    validate_symbol(symbol)
    begin, finish = strict_date(start), strict_date(end)
    if begin > finish or not isinstance(payload, dict):
        raise ValueError("Malformed mock source input or date range")
    if payload.get("symbol") != symbol or payload.get("timeframe") != "D":
        raise ValueError("Incompatible source symbol or timeframe")
    if payload.get("exchange") not in ("TWSE", "TPEx", "TPEX"):
        raise ValueError("Unknown historical market/exchange")
    # Provider docs warn market and security type may be missing. 'EQUITY'
    # may also label a non-common-share product; never assert common stock.
    if adjusted:
        if payload.get("adjusted") is not True:
            raise ValueError("Requested adjusted series without explicit adjustment flag")
    elif payload.get("adjusted") is True:
        raise ValueError("Unadjusted price source unexpectedly adjusted")
    rows = payload.get("data")
    if not isinstance(rows, list) or len(rows) > 600:
        raise ValueError("Missing or oversized historical source response")
    if not rows:
        return {
            "source_observation": "EMPTY_UNVERIFIED_NOT_PROOF_OF_MARKET_CLOSURE",
            "observed_rows": 0,
            "priced_rows": 0,
            "invalid_ohlcv": 0,
            "zero_volume_reported": 0,
            "turnover_missing_rows": 0,
            "ordinary_share_issuer_PIT": "NOT_VERIFIED",
            "venue_holiday_and_halt_calendar": "NOT_VERIFIED",
        }
    dates = set()
    valid, invalid, zero_volume, missing_turnover = 0, 0, 0, 0
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Unexpected OHLCV row type")
        day = strict_date(row.get("date"))
        if day < begin or day > finish or day in dates:
            raise ValueError("Out of bound or duplicate historical stock date")
        dates.add(day)
        values = []
        for field in ("open", "high", "low", "close", "volume"):
            value = row.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                invalid += 1
                break
            values.append(value)
        else:
            o, h, l, c, volume = values
            if min(o, h, l, c) <= 0 or h < max(o, c, l) or l > min(o, c, h) or volume < 0 or int(volume) != volume:
                invalid += 1
            else:
                valid += 1
                if volume == 0:
                    zero_volume += 1
        turnover = row.get("turnover")
        if turnover is None:
            missing_turnover += 1
        elif (isinstance(turnover, bool) or not isinstance(turnover, (int, float))
              or not math.isfinite(turnover) or turnover < 0):
            raise ValueError("Malformed optional turnover")
    return {
        "source_observation": "SOURCE_ROWS_OBSERVED_NOT_VENUE_OR_ISSUER_CERTIFIED",
        "observed_rows": len(rows),
        "priced_rows": valid,
        "invalid_ohlcv": invalid,
        "zero_volume_reported": zero_volume,
        "turnover_missing_rows": missing_turnover,
        "first_observed_day": min(dates).isoformat(),
        "last_observed_day": max(dates).isoformat(),
        "price_series_adjusted": bool(adjusted),
        "daily_volume_unit": "shares_not_lots",
        "daily_volume_components_official_reconciliation": "NOT_VERIFIED",
        "ordinary_share_issuer_PIT": "NOT_VERIFIED",
        "venue_holiday_and_halt_calendar": "NOT_VERIFIED",
        "source_original_bytes_immutable_SHA_and_retention": "NOT_VERIFIED",
        "broker_actual_fill": "NOT_VERIFIED",
    }


def offline_review() -> dict:
    # Single known symbol is only a request-planning example; not a real
    # ticker test, and cannot be promoted as a completed historic-source run.
    windows = plan_windows("2330", RESEARCH_START, RESEARCH_END)
    return {
        "schema": SCHEMA,
        "review_registered": "2026-11-13",
        "provider": "Fugle marketdata API",
        "official_provider_docs": [ENDPOINT_DOCS, PRICING_DOCS, TERMS_DOCS, API_DOCS],
        "documented_earliest_equity_history_year": 2010,
        "proposed_research_start": RESEARCH_START,
        "proposed_research_end": RESEARCH_END,
        "documented_free_tier_history_rate_per_minute": FUGLE_FREE_DOCUMENTED_HISTORY_RATE_PER_MINUTE,
        "free_tier_requires_an_own_valid_API_key": True,
        "single_query_strictly_under_one_calendar_year": True,
        "safe_300_day_segments_per_one_example_symbol": len(windows),
        "example_symbol_request_window_plan": windows,
        "all_twse_tpex_ordinary_issuer_pit_codes_identified": False,
        "provider_delisted_history_and_code_reuse_coverage_proven": False,
        "doc_daily_volume_include_odd_lot_block_trade_semantics_reconciled": False,
        "provider_doc_baseline_volume_is_shares_not_lots": True,
        "adjusted_true_does_not_prove_PIT_entitlement_or_sellability": True,
        "complete_venue_holidays_suspensions_and_execution": False,
        "data_use_bulk_acquisition_and_long_term_private_backup_rights_checked": False,
        "new_real_provider_HTTP_requests": FUGLE_ONLINE_MARKET_REQUESTS_IN_THIS_STAGE,
        "created_or_requested_API_credentials": False,
        "historic_issuer_conditions_and_all_market_profit_claimed": False,
        "exposure": "CANDIDATE_ONLY_STOP_REVIEW_REQUIRED",
        "required_gates": {gate: "NOT_VERIFIED" for gate in UNVERIFIED_GATES},
    }


def outputs() -> dict[str, bytes]:
    manifest = offline_review()
    report = canonical(manifest)
    gate = {
        "status": "STOP_REVIEW_REQUIRED",
        "reason": "FREE_ACCESS_NOT_SOURCE_LICENSE_OR_COMPLETE_PIT_MARKET_HISTORY",
        "review_manifest_sha256": sha(report),
        "review_manifest_bytes": len(report),
        "new_source_requests": 0,
        "actual_full_market_backtest": False,
        "production_scanner_or_trading_changes": False,
    }
    return {"source_feasibility.json": report, "quality_gate.json": canonical(gate)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    data = outputs()
    if args.verify:
        for name, content in data.items():
            path = args.out / name
            if path.is_symlink() or not path.is_file() or path.read_bytes() != content:
                raise ValueError("Cross-run Fugle source preflight bytes mismatched: " + name)
    else:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, content in data.items():
            (args.out / name).write_bytes(content)
    print(json.dumps({
        "status": "STOP_REVIEW_REQUIRED",
        "example_single_symbol_windows": len(offline_review()["example_symbol_request_window_plan"]),
        "actual_market_requests": 0,
        "verified_replay": args.verify,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
