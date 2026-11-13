"""Single one-stock historical Fugle API pilot with explicit manual key/rights gate.

Offline default runs deterministically with synthetic K only.
Live request is limited to ONE GET, fixed 2330/2024-01-02..2024-08-31,
unadjusted daily K, no retry/redirect. Raw quote JSON is NEVER persisted
or uploaded. API key is read only from GitHub Actions secret at execution.
This is NOT an all-market historical study, a PIT delisted registry,
or permission for mass archive / production trading.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from research_backtest.fugle_historical_source_admission_offline import (
    validate_synthetic_response, canonical, sha, plan_windows,
)
from research_backtest.fugle_one_stock_forward_response import (
    source_row_forward_preview, verify_no_trade_promotion,
)

SYMBOL = "2330"
START = "2024-01-02"
END = "2024-08-31"
ENDPOINT = "https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/2330"
HEADERS = {"Accept": "application/json", "User-Agent": "TW-Volume-Research-One-Authorized-Historical-Sample/1"}
SOURCE_FIELDS = "open,high,low,close,volume,turnover,change"
MAX_RESPONSE_BYTES = 1_000_000
SCHEMA = "FUGLE_ONE_PRIVATE_PERSONAL_2024_SOURCE_PILOT_V1"
UNVERIFIED = (
    "full_historical_TWSE_TPEX_common_stock_pit_and_delisted_population",
    "exact_market_venue_trading_calendar_and_suspended_security",
    "cross_vendor_volume_including_odd_lot_block_trade_semantics",
    "all_historical_actions_adjusted_total_returns_asof",
    "actual_order_fills_cash_saleable_settlement_and_costs",
    "raw_bulk_history_retention_and_redistribution_rights",
    "full_market_OOS_net_strategy_profitability",
)


class StopSource(Exception):
    pass


class StrictNoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None


def request_url() -> str:
    # One immutable exact target, one-month-to-300-day historical API window.
    assert len(plan_windows(SYMBOL, START, END)) == 1
    return ENDPOINT + "?" + urllib.parse.urlencode({
        "from": START,
        "to": END,
        "timeframe": "D",
        "adjusted": "false",
        "fields": SOURCE_FIELDS,
        "sort": "asc",
    })


def _unique_pairs(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise StopSource("Repeated JSON key in provider response")
        result[k] = v
    return result


def _bad_constant(value):
    raise StopSource("Non-finite token in provider response")


def fetch_once(*, key: str, opener=None) -> tuple[dict, str, int]:
    if not isinstance(key, str) or not (12 <= len(key) <= 2048) or any(
        c in key for c in "\r\n\x00"
    ):
        raise StopSource("Missing or malformed FUGLE_MARKETDATA_API_KEY (never print key)")
    url = request_url()
    if urllib.parse.urlparse(url).scheme != "https" or not url.startswith(ENDPOINT + "?"):
        raise StopSource("Fugle source URL mutated")
    req = urllib.request.Request(
        url, headers={**HEADERS, "X-API-KEY": key}, method="GET"
    )
    open_url = opener or urllib.request.build_opener(StrictNoRedirect()).open
    try:
        with open_url(req, timeout=30) as response:
            if getattr(response, "status", 200) != 200:
                raise StopSource("One allowed provider request failed: non-200")
            if response.geturl() != url:
                raise StopSource("Unexpected Fugle redirect, no fallback")
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        # No retry for 401, 403, 429 or any HTTP status.
        raise StopSource("One allowed Fugle request failed with HTTP " + str(exc.code)) from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise StopSource("One allowed Fugle request failed with network error") from None
    if not body or len(body) > MAX_RESPONSE_BYTES:
        raise StopSource("Original Fugle response empty or exceeds immutable cap")
    try:
        payload = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_pairs,
                             parse_constant=_bad_constant)
    except (ValueError, UnicodeDecodeError) as exc:
        raise StopSource("Provider response is not valid UTF-8 JSON") from None
    if not isinstance(payload, dict):
        raise StopSource("Provider JSON response is not an object")
    return payload, sha(body), len(body)


def fake_response() -> dict:
    # Plainly synthetic, not an exchange holiday or provider market recording.
    first = dt.date.fromisoformat(START)
    rows = []
    day = first
    while len(rows) < 90:
        if day.weekday() < 5:
            vol = 3000 if len(rows) == 62 else 1000
            rows.append({
                "date": day.isoformat(), "open": 100.0, "high": 102.0,
                "low": 99.0, "close": 101.0, "volume": vol,
                "turnover": vol * 100, "change": 1.0,
            })
        day += dt.timedelta(days=1)
    return {"symbol": SYMBOL, "exchange": "TWSE", "market": "TSE",
            "type": "EQUITY", "timeframe": "D", "data": rows}


def count_frozen_spikes(payload: dict) -> dict:
    rows = sorted(payload["data"], key=lambda r: r["date"])
    out = 0
    # Prior 60 valid priced trading observations, not 60 calendar days.
    # Unverified venue days / zero-volume rows never count as executable fills.
    for i in range(60, len(rows)):
        t, v = rows[i], rows[i]["volume"]
        if t["close"] <= t["open"] or v <= 0:
            continue
        prior = [r["volume"] for r in rows[i-60:i]]
        denominators = (prior[-1], sum(prior[-5:])/5, sum(prior)/60)
        if any(base > 0 and v >= 2 * base for base in denominators):
            out += 1
    return {
        "confirmed_red_K_volume_2x_count": out,
        "complete_prior_60_bar_evaluation_points": max(0, len(rows)-60),
        "source_venue_and_issuer_pit_not_verified": True,
        "signals_for_quality_check_only_not_trade_entry": True,
    }


def report(payload: dict, *, source_kind: str, raw_sha: str | None = None,
           raw_len: int | None = None) -> dict:
    if source_kind not in ("OFFLINE_SYNTHETIC", "LIVE_ONE_USER_AUTHORIZED_PERSONAL_REQUEST"):
        raise StopSource("Unknown source kind")
    result = validate_synthetic_response(payload, SYMBOL, START, END, adjusted=False)
    if result["observed_rows"] < 61:
        raise StopSource("Not enough observed days to establish complete 60 prior K bars")
    if result["invalid_ohlcv"] > 0 or result["priced_rows"] != result["observed_rows"]:
        raise StopSource("Malformed source OHLCV: cannot count signals safely")
    if result["zero_volume_reported"] > 0:
        raise StopSource("Unresolved zero-volume trading day: no speculative signal")
    for row in payload["data"]:
        if "turnover" not in row or row["turnover"] is None:
            raise StopSource("Source turnover field absent")
    counts = count_frozen_spikes(payload)
    forward = source_row_forward_preview(payload["data"])
    verify_no_trade_promotion(
        forward,
        counted_signals=counts["confirmed_red_K_volume_2x_count"],
        priced_rows=result["priced_rows"],
    )
    return {
        "schema": SCHEMA,
        "source_kind": source_kind,
        "retrieved_original_json_sha256_from_memory_only": raw_sha,
        "source_original_response_bytes": raw_len,
        "symbol": SYMBOL,
        "window": {"from": START, "to": END, "adjusted": False,
                   "timeframe": "D", "volume_unit": "shares"},
        "observed_rows": result["observed_rows"],
        "priced_rows": result["priced_rows"],
        "earliest_observed_day": result["first_observed_day"],
        "last_observed_day": result["last_observed_day"],
        "source_reported_market": payload["exchange"],
        "day_K_versus_FinMind_round_odd_block_volume_reconciled": False,
        "original_raw_provider_json_uploaded_or_retained": False,
        "real_API_requests_in_this_execution": int(source_kind.startswith("LIVE")),
        "confirmed_red_K_volume_2x_quality_check": counts,
        "gross_source_row_forward_Tplus1_3_5_descriptive_only": forward,
        "all_external_gates": {g: "NOT_VERIFIED" for g in UNVERIFIED},
        "licensing_for_bulk_market_10yr_download_not_inferred_from_free_account": True,
        "quality_status": "STOP_REVIEW_REQUIRED",
        "real_executable_fills_or_strategy_PnL_computed": False,
    }


def output(report_data: dict) -> dict[str, bytes]:
    b = canonical(report_data)
    quality_gate = {
        "schema": SCHEMA,
        "status": "STOP_REVIEW_REQUIRED",
        "report_sha256": hashlib.sha256(b).hexdigest(),
        "report_bytes": len(b),
        "raw_immutable_provider_bytes_retained": False,
        "independent_provider_source_bytes_replay_proven": False,
        "all_market_issuer_pit_and_net_pnl": "NOT_VERIFIED",
    }
    return {"metadata_only.json": b, "quality_gate.json": canonical(quality_gate)}


def verify_bytes(folder: Path) -> dict:
    mfile, gfile = folder / "metadata_only.json", folder / "quality_gate.json"
    if any(p.is_symlink() or not p.is_file() or p.stat().st_size > 25_000
           for p in (mfile, gfile)):
        raise StopSource("Missing, link or oversized metadata-only archived file")
    mbytes, gbytes = mfile.read_bytes(), gfile.read_bytes()
    man, gate = json.loads(mbytes), json.loads(gbytes)
    if canonical(man) != mbytes or canonical(gate) != gbytes or output(man) != {
        "metadata_only.json": mbytes, "quality_gate.json": gbytes
    }:
        raise StopSource("Metadata artifact changed between independent jobs")
    if (man.get("schema") != SCHEMA or gate.get("schema") != SCHEMA or
        man.get("quality_status") != "STOP_REVIEW_REQUIRED" or
        gate.get("status") != "STOP_REVIEW_REQUIRED" or
        set(man.get("all_external_gates", {}).values()) != {"NOT_VERIFIED"} or
        set(man.get("all_external_gates", {})) != set(UNVERIFIED) or
        man.get("real_executable_fills_or_strategy_PnL_computed") is not False or
        man.get("original_raw_provider_json_uploaded_or_retained") is not False or
        gate.get("raw_immutable_provider_bytes_retained") is not False or
        gate.get("independent_provider_source_bytes_replay_proven") is not False or
        man.get("real_API_requests_in_this_execution") not in (0, 1)):
        raise StopSource("Historical external/PIT rights failed-closed guard breached")
    try:
        verify_no_trade_promotion(
            man["gross_source_row_forward_Tplus1_3_5_descriptive_only"],
            counted_signals=man["confirmed_red_K_volume_2x_quality_check"]["confirmed_red_K_volume_2x_count"],
            priced_rows=man["priced_rows"],
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise StopSource("Gross outcome evidence must remain bounded and fail-closed") from exc
    if man["source_kind"] == "OFFLINE_SYNTHETIC" and man["real_API_requests_in_this_execution"] != 0:
        raise StopSource("Fake results misrepresented as live")
    if man["source_kind"].startswith("LIVE") and (
        man["real_API_requests_in_this_execution"] != 1 or
        not isinstance(man.get("retrieved_original_json_sha256_from_memory_only"), str) or
        len(man["retrieved_original_json_sha256_from_memory_only"]) != 64
    ):
        raise StopSource("Live source SHA marker missing")
    return man


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=["offline", "live"], default="offline")
    p.add_argument("--confirm-one-personal-noncommercial-request",
                   action="store_true")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.verify:
        m = verify_bytes(a.out)
    elif a.mode == "offline":
        m = report(fake_response(), source_kind="OFFLINE_SYNTHETIC")
    else:
        if not a.confirm_one_personal_noncommercial_request:
            raise StopSource("Live one-request consent flag absent, no HTTP attempted")
        key = os.getenv("FUGLE_MARKETDATA_API_KEY", "")
        if not key:
            raise StopSource("FUGLE_MARKETDATA_API_KEY secret missing, no HTTP attempted")
        payload, digest, n = fetch_once(key=key)
        m = report(payload, source_kind="LIVE_ONE_USER_AUTHORIZED_PERSONAL_REQUEST",
                   raw_sha=digest, raw_len=n)
    if not a.verify:
        a.out.mkdir(parents=True, exist_ok=False)
        for name, content in output(m).items():
            (a.out / name).write_bytes(content)
    print(json.dumps({
        "quality": "STOP_REVIEW_REQUIRED",
        "source_kind": m["source_kind"],
        "priced_rows": m["priced_rows"],
        "candidate_volume_spikes": m["confirmed_red_K_volume_2x_quality_check"][
            "confirmed_red_K_volume_2x_count"
        ],
        "all_external_gates": "NOT_VERIFIED",
        "raw_quotes_written": False,
        "independent_metadata_verified": a.verify,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
