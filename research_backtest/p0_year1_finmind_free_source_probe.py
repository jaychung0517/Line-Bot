"""P0: bounded FinMind FREE noncommercial historical-source readiness probe.

ONE six-request plan; no token, paid endpoints, mass acquisition, ticker strategy,
price optimization, trading, or claims of historic PIT issuer-day completeness.
Raw API response envelopes are private and SHA256-sealed, never in Git.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.finmindtrade.com/api/v4/data"
SCHEMA = "P0_YEAR1_FINMIND_FREE_SIX_SOURCE_PROBE_V1"
START = "2023-01-01"  # up to 500 prior valid source trading bars for first 2025/11 events
END = "2026-11-13"
MAX_BYTES = 16 * 1024 * 1024
MAX_ATTEMPTS = 2
RETRYABLE = {408, 429, 500, 502, 503, 504}
PLAN = (
    ("stock_info", "TaiwanStockInfo", None, None, None),
    ("trading_dates", "TaiwanStockTradingDate", None, None, None),
    ("delistings", "TaiwanStockDelisting", None, START, END),
    ("listed_price_qa", "TaiwanStockPrice", "2330", START, END),
    ("otc_price_qa", "TaiwanStockPrice", "8069", START, END),
    ("delisted_price_qa", "TaiwanStockPrice", "3454", START, END),
)
PRICE_FIELDS = {"date", "stock_id", "Trading_Volume", "Trading_money",
                "open", "max", "min", "close", "spread", "Trading_turnover"}
REQUIRED = {
    "TaiwanStockInfo": {"date", "stock_id", "stock_name", "type"},
    "TaiwanStockTradingDate": {"date"},
    "TaiwanStockDelisting": {"date", "stock_id", "stock_name"},
    "TaiwanStockPrice": PRICE_FIELDS,
}

def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()

def serial(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")

def query(plan_item) -> str:
    name, dataset, code, start, end = plan_item
    if plan_item not in PLAN or not re.fullmatch(r"[a-z_]+", name):
        raise ValueError("Unapproved fixed research request")
    args = {"dataset": dataset}
    if code is not None:
        args["data_id"] = code
    if start is not None:
        args["start_date"] = start
    if end is not None:
        args["end_date"] = end
    return API + "?" + urllib.parse.urlencode(args)

def fetch(plan_item, opener=urllib.request.urlopen, sleeper=time.sleep) -> bytes:
    url = query(plan_item)
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "TWVolume-Noncommercial-Free-Source-QA/1.0",
    })
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with opener(req, timeout=30) as response:
                final = response.geturl() if hasattr(response, "geturl") else url
                if final != url:
                    raise ValueError("FinMind source redirected; stop")
                blob = response.read(MAX_BYTES + 1)
            if not blob or len(blob) > MAX_BYTES:
                raise ValueError("Empty/oversized provider response")
            return blob
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE or attempt == MAX_ATTEMPTS:
                raise ValueError("FinMind HTTP " + str(exc.code)) from exc
            sleeper(4 * attempt)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == MAX_ATTEMPTS:
                raise ValueError("FinMind request timed out or disconnected") from exc
            sleeper(4 * attempt)
    raise RuntimeError("unreachable")

def inspect(plan_item, raw: bytes) -> dict:
    name, dataset, code, start, end = plan_item
    if len(raw) > MAX_BYTES:
        raise ValueError("Source body exceeds max")
    envelope = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(envelope, dict) or str(envelope.get("status")) != "200":
        raise ValueError("Provider returned non-200 status/envelope")
    rows = envelope.get("data")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty or malformed FinMind data (not full-market proof)")
    if len(rows) > 400000:
        raise ValueError("Unbounded provider source record count")
    keys = REQUIRED[dataset]
    observed_days, observed_codes, categories, zero_prices = set(), set(), set(), 0
    unknown_info_dates = 0
    duplicate_price_days = set()
    for row in rows:
        if not isinstance(row, dict) or not keys.issubset(row):
            raise ValueError("FinMind source schema drift")
        raw_day = row["date"]
        if dataset == "TaiwanStockInfo" and raw_day in (None, "", "None"):
            # Provider has real legacy issuer records with date=null. Never invent PIT dates.
            day = None
            unknown_info_dates += 1
        else:
            day = dt.date.fromisoformat(str(raw_day)).isoformat()
        if day is not None:
            if start is not None and day < start or end is not None and day > end:
                raise ValueError("Source contains out-of-request date")
            observed_days.add(day)
        if dataset != "TaiwanStockTradingDate":
            sid = str(row["stock_id"])
            if not sid:
                raise ValueError("Empty stock ID")
            observed_codes.add(sid)
        if dataset == "TaiwanStockInfo":
            categories.add(str(row["type"]))
        if dataset == "TaiwanStockPrice":
            if str(row["stock_id"]) != code:
                raise ValueError("Unexpected stock ID in per-stock FREE response")
            if day in duplicate_price_days:
                raise ValueError("Duplicate date in per-stock price source")
            duplicate_price_days.add(day)
            values = [float(row[x]) for x in ("open", "max", "min", "close")]
            vol = float(row["Trading_Volume"])
            money = float(row["Trading_money"])
            if any(not math.isfinite(x) or x < 0 for x in (*values, vol, money)):
                raise ValueError("Invalid negative/nonfinite original price/volume")
            if any(x == 0 for x in values) or vol == 0:
                zero_prices += 1
            elif values[1] < max(values[0], values[2], values[3]) or values[2] > min(values[0], values[1], values[3]):
                # This validation only tests the three predeclared TWSE/TPEx listed/delisted QA codes.
                raise ValueError("Inconsistent OHLC for QA code")
    sample_period = sum(START <= d <= END for d in observed_days)
    year_days = sum("2025-11-13" <= d <= END for d in observed_days)
    return {
        "records": len(rows),
        "unique_codes": len(observed_codes) if dataset != "TaiwanStockTradingDate" else None,
        "unique_dates": len(observed_days),
        "source_first_date": min(observed_days) if observed_days else None,
        "source_last_date": max(observed_days) if observed_days else None,
        "stock_info_undated_rows_unsafe_for_PIT": unknown_info_dates if dataset == "TaiwanStockInfo" else None,
        "dates_in_2023_2026_window": sample_period,
        "dates_in_year1_event_window": year_days,
        "observed_source_market_types": sorted(categories) if dataset == "TaiwanStockInfo" else None,
        "zero_price_or_zero_volume_days_QA_only": zero_prices if dataset == "TaiwanStockPrice" else None,
        "historical_ordinary_share_PIT_completeness_verified": False,
    }

def collect(out: Path, downloader=fetch, sleeper=time.sleep, *, only_info=False) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    records = []
    for index, spec in enumerate(PLAN):
        entry = {
            "request_key": spec[0], "dataset": spec[1], "data_id": spec[2],
            "start_date": spec[3], "end_date": spec[4],
            "url": query(spec), "collected_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "state": "SOURCE_NOT_VERIFIED",
        }
        if only_info and spec[0] != "stock_info":
            entry["state"] = "SOURCE_NOT_REQUESTED_IN_THIS_SINGLE_SOURCE_REPAIR"
            records.append(entry)
            continue
        try:
            raw = downloader(spec)
            summary = inspect(spec, raw)
            path = f"raw/{index:02d}_{spec[0]}.json"
            p = out / path
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(raw)
            entry.update(state="SOURCE_VALID", file=path, bytes=len(raw),
                         sha256=digest(raw), observed=summary)
        except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
            entry.update(state="SOURCE_FAILED_REVIEW_REQUIRED",
                         error_type=type(exc).__name__, error_summary=str(exc)[:100])
        records.append(entry)
        if index < len(PLAN) - 1:
            sleeper(1.6)
    manifest = {
        "schema": SCHEMA, "plan": "fixed six FREE requested sources, no token",
        "targeted_info_repair_only": bool(only_info),
        "license": "FinMind Free noncommercial-private-only; verify indefinite-retention rights",
        "source_documentation": "https://finmind.github.io/tutor/TaiwanMarket/Technical/",
        "requested_year1_window": ["2025-11-13", END],
        "requested_warmup_start": START,
        "free_technical_probe_not_all_market_backfill": True,
        "stock_info_is_not_point_in_time_complete_listing_history": True,
        "stock_delisting_is_retrospective_lead_not_full_company_registry": True,
        "no_bulk_or_paid_endpoint": True,
        "no_automatic_subscription": True,
        "dataset_results": records,
        "valid_source_count": sum(x["state"] == "SOURCE_VALID" for x in records),
        "full_market_historical_ordinary_issuer_day_complete": False,
        "quality_gate": "STOP_REVIEW_REQUIRED",
    }
    (out / "manifest.json").write_bytes(serial(manifest))
    if not manifest["valid_source_count"]:
        raise ValueError("All six FinMind Free sources failed closed; preserved manifest")
    return manifest

def verify(out: Path) -> dict:
    m = json.loads((out / "manifest.json").read_bytes())
    if (m.get("schema") != SCHEMA or m.get("quality_gate") != "STOP_REVIEW_REQUIRED"
        or m.get("full_market_historical_ordinary_issuer_day_complete") is not False
        or m.get("no_bulk_or_paid_endpoint") is not True
        or len(m.get("dataset_results", [])) != len(PLAN)):
        raise ValueError("Source manifest/quality gate invalid")
    count = 0
    for spec, entry in zip(PLAN, m["dataset_results"]):
        if (entry["url"] != query(spec) or entry["dataset"] != spec[1]
                or entry["request_key"] != spec[0] or entry["data_id"] != spec[2]
                or entry["start_date"] != spec[3] or entry["end_date"] != spec[4]):
            raise ValueError("Source request parameters changed")
        if entry["state"] == "SOURCE_VALID":
            p = out / entry["file"]
            if p.is_symlink() or not p.is_file():
                raise ValueError("Original source absent")
            raw = p.read_bytes()
            if digest(raw) != entry["sha256"] or len(raw) != entry["bytes"]:
                raise ValueError("Original source SHA/size invalid")
            if inspect(spec, raw) != entry["observed"]:
                raise ValueError("Source rows or summary changed")
            count += 1
        elif entry["state"] not in ("SOURCE_FAILED_REVIEW_REQUIRED",
                                    "SOURCE_NOT_REQUESTED_IN_THIS_SINGLE_SOURCE_REPAIR"):
            raise ValueError("Unknown admission status")
    if count != m["valid_source_count"]:
        raise ValueError("Source count changed")
    return {"verified_source_count": count, "expected_source_count": len(PLAN),
            "manifest_sha256": digest((out / "manifest.json").read_bytes()),
            "full_market_year1_verified": False, "gate": "STOP_REVIEW_REQUIRED"}

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--only-info", action="store_true",
                        help="Exactly one Free stock-info request, no repeated price history GETs")
    args = parser.parse_args()
    result = verify(args.out) if args.verify else collect(args.out, only_info=args.only_info)
    if args.verify:
        print(json.dumps(result, sort_keys=True))
    else:
        print(json.dumps({"status": result["quality_gate"], "free_sources": [
            {"key": r["request_key"], "state": r["state"],
             "records": r.get("observed", {}).get("records"),
             "year1_dates": r.get("observed", {}).get("dates_in_year1_event_window"),
             "error": r.get("error_type")}
            for r in result["dataset_results"]
        ]}, sort_keys=True))
if __name__ == "__main__":
    main()
