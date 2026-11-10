"""Bounded TWSE/TPEx public-source reconnaissance with safe retries.

Official-first QA only. Endpoints are snapshots or provider-defined windows;
a returned row is NOT evidence of full historical coverage or PIT availability.
No login, brokerage credentials, FinMind paid APIs, LINE, or trading.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

MAX_ATTEMPTS = 5                  # Initial request + up to 4 retries.
TIMEOUT_SECONDS = 20
MAX_BODY_BYTES = 12 * 1024 * 1024
RETRYABLE_HTTP = frozenset((408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524))
OFFICIAL_HOSTS = frozenset(("openapi.twse.com.tw", "www.tpex.org.tw", "www.twse.com.tw"))
SOURCES = (
    ("twse_halt_notices", "https://openapi.twse.com.tw/v1/exchangeReport/TWTAWU",
     "twse", "current_or_provider_window_not_verified"),
    ("twse_holiday_schedule", "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule",
     "twse", "published_year_not_full_historical_calendar"),
    ("twse_dividend_notices", "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL",
     "twse", "notice_snapshot_not_adjusted_history"),
    ("twse_daily_prices", "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL",
     "twse", "latest_daily_snapshot_not_20y_history"),
    ("tpex_halt_history", "https://www.tpex.org.tw/openapi/v1/tpex_spendi_history",
     "tpex", "history_depth_and_listing_identity_unverified"),
    ("tpex_daily_quotes", "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes",
     "tpex", "latest_snapshot_not_20y_history"),
)
GATES = ("historical_universe", "official_calendar", "corporate_actions",
         "point_in_time_availability", "license", "cross_vendor")


class SourceRequestError(Exception):
    def __init__(self, category: str, attempts: int, http_status: int | None = None):
        super().__init__(category)
        self.category = category
        self.attempts = attempts
        self.http_status = http_status


def _delay(attempt: int, retry_after: str | None, jitter) -> float:
    base = min(30.0, float(2 ** attempt))
    if retry_after:
        try:
            base = max(base, min(30.0, float(retry_after)))
        except (ValueError, OverflowError):
            pass
    return min(30.0, base + max(0.0, min(0.5, float(jitter()))))


def download_json(url: str, *, opener=urllib.request.urlopen, sleep=time.sleep,
                  jitter=random.random, max_attempts: int = MAX_ATTEMPTS) -> tuple[bytes, int]:
    """Retry transient errors only; never retry access-denied or bad parameters."""
    from urllib.parse import urlsplit

    u = urlsplit(url)
    if (u.scheme != "https" or u.hostname not in OFFICIAL_HOSTS or u.username or u.password
            or (u.hostname == "www.twse.com.tw" and u.path != "/rwd/zh/afterTrading/MI_INDEX")):
        raise ValueError("Official source URL must match an approved HTTPS hostname and path")
    if not 1 <= max_attempts <= MAX_ATTEMPTS:
        raise ValueError("max_attempts outside bounded range")
    request = urllib.request.Request(
        url, headers={"Accept": "application/json",
                      "User-Agent": "TaiwanStockHistoricalQuality/1.0 (research; bounded)"})
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(request, timeout=TIMEOUT_SECONDS) as response:
                raw = response.read(MAX_BODY_BYTES + 1)
            if len(raw) > MAX_BODY_BYTES:
                raise SourceRequestError("response_too_large", attempt)
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE_HTTP or attempt >= max_attempts:
                raise SourceRequestError("http_error", attempt, exc.code) from exc
            header = exc.headers.get("Retry-After") if exc.headers is not None else None
            sleep(_delay(attempt, header, jitter))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt >= max_attempts:
                raise SourceRequestError("network_retry_exhausted", attempt) from exc
            sleep(_delay(attempt, None, jitter))
    raise AssertionError("Unreachable: bounded retry exhausted")


def summarize_raw(raw: bytes) -> dict:
    """Do not infer historical completeness or no halts from an empty response."""
    payload = json.loads(raw.decode("utf-8-sig"))
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict) and isinstance(payload.get("data"), list):
        rows = payload["data"]
    else:
        raise ValueError("Unsupported official API JSON shape")
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("Official API rows must be JSON objects")
    fields = sorted({key for row in rows[:200] for key in row})[:100]
    return {"state": "observed" if rows else "empty_not_verified",
            "rows": len(rows), "sample_fields": fields}


def run(out: Path, *, downloader=download_json, sleep=time.sleep) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    entries = []
    for index, (name, url, market, coverage_policy) in enumerate(SOURCES):
        entry = {"name": name, "market": market, "url": url,
                 "coverage_policy": coverage_policy,
                 "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        try:
            raw, attempts = downloader(url)
            filename = f"{index:02d}_{name}.json"
            (out / filename).write_bytes(raw)
            entry.update(file=filename, sha256=hashlib.sha256(raw).hexdigest(),
                         bytes=len(raw), attempts=attempts)
            try:
                entry.update(summarize_raw(raw))
            except (UnicodeError, ValueError, TypeError, json.JSONDecodeError):
                entry.update(state="schema_invalid")
        except SourceRequestError as exc:
            entry.update(state="request_failed", attempts=exc.attempts,
                         error_type=exc.category, http_status=exc.http_status)
        entries.append(entry)
        if index + 1 < len(SOURCES):
            sleep(1.5)            # Keep calls low-rate even after an endpoint error.

    report = {"schema_version": 1, "scope": "bounded_official_public_probe_not_market_coverage",
              "official_first": True, "sources": entries, "max_attempts": MAX_ATTEMPTS,
              "gates": {g: "NOT_VERIFIED" for g in GATES},
              "coverage_denominator": None, "quality_review_approved": False,
              "pattern_labels_enabled": False, "trade_simulation_enabled": False,
              "next_stage_started": False,
              "warnings": [
                  "TWSE open-data and TPEx open-data windows must be independently verified",
                  "Current/trading-day snapshots do not prove 10-20 years historical coverage",
                  "No result is proof that a stock was never suspended",
                  "TWSE and TPEx listings, delistings and code reuse remain unverified",
                  "No brokerage or paid feed was queried",
              ]}
    (out / "quality_report.json").write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("history-quality-output"))
    args = parser.parse_args()
    report = run(args.out)
    print(json.dumps({"official_first": True, "sources": [
        {"name": x["name"], "state": x["state"], "attempts": x.get("attempts"),
         "rows": x.get("rows"), "http_status": x.get("http_status")}
        for x in report["sources"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
