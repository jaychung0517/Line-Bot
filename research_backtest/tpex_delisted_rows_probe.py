"""Read-only, 10-row official TPEx terminated-listing API qualification.

Endpoint and POST fields derived from official 2026-11-11 page + scripts
(#43013935293, #43014663196). NEVER batch all years or infer PIT/stock type.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://www.tpex.org.tw/www/zh-tw/company/deListed"
PAGE = "https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html"
PARAMS = {"code": "", "date": "", "reason": "-1", "response": "json",
          "paging-offset": "0", "paging-size": "10"}
MAX_REQUESTS = 5
MAX_BYTES = 4 * 1024 * 1024
RETRY_CODES = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}


class DelistAPIError(Exception):
    def __init__(self, kind: str, attempts: int, status: int | None = None):
        super().__init__(kind)
        self.kind, self.attempts, self.status = kind, attempts, status


def request(*, opener=urllib.request.urlopen, sleeper=time.sleep,
            jitter=random.random, max_attempts=MAX_REQUESTS) -> tuple[bytes, int]:
    if not 1 <= max_attempts <= MAX_REQUESTS:
        raise ValueError("Only bounded 10-record official request permitted")
    body = urllib.parse.urlencode(PARAMS).encode("ascii")
    req = urllib.request.Request(URL, data=body, headers={
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Referer": PAGE,
        "User-Agent": "TWVolumeTPExDelistingQA/1.0 (bounded research)",
    }, method="POST")
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(req, timeout=20) as response:
                if hasattr(response, "geturl") and response.geturl() != URL:
                    raise DelistAPIError("unapproved_redirect", attempt)
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise DelistAPIError("response_too_large", attempt)
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_CODES or attempt == max_attempts:
                raise DelistAPIError("http_error", attempt, exc.code) from exc
            try:
                after = min(30, float(exc.headers.get("Retry-After", 0))) if exc.headers else 0
            except (ValueError, OverflowError):
                after = 0
            sleeper(min(30, max(2 ** attempt, after) + max(0, min(.5, float(jitter())))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise DelistAPIError("network_retry_exhausted", attempt) from exc
            sleeper(min(30, 2 ** attempt + max(0, min(.5, float(jitter())))))
    raise AssertionError("Bounded retry exhausted")


def summarize(raw: bytes) -> dict:
    payload = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("Unexpected JSON root")
    if str(payload.get("stat", "")).lower() not in ("ok",):
        raise ValueError("Official API status is not OK")
    tables = payload.get("tables")
    if isinstance(tables, list) and len(tables) == 1:
        table = tables[0]
        if not isinstance(table, dict):
            raise ValueError("Unexpected official table")
        rows = table.get("data")
        headers = table.get("fields")
        if not isinstance(headers, list) or not isinstance(rows, list):
            raise ValueError("Official fields or table rows missing")
    elif isinstance(payload.get("data"), list):
        rows = payload["data"]
        headers = payload.get("fields", [])
        if not isinstance(headers, list):
            raise ValueError("Unexpected field names")
    else:
        raise ValueError("No approved first-page data shape")
    if len(rows) > 10:
        raise ValueError("Exceeded documented single-page row limit")
    if any(not isinstance(row, list) or len(row) < 5 for row in rows):
        raise ValueError("TPEx response row shape is not yet qualified")
    if not all(isinstance(h, str) for h in headers):
        raise ValueError("Unexpected historical delisting field types")
    return {
        "state": "page_rows_observed" if rows else "no_rows_unverified",
        "page_records": len(rows),
        "total_count_unverified": payload.get("totalCount")
        if isinstance(payload.get("totalCount"), int) else None,
        "official_headers": headers[:30],
        "sample_rows_uninterpreted": rows[:3],
        "full_historical_coverage_verified": False,
        "issuer_type_verified": False,
        "listing_interval_verified": False,
        "point_in_time_verified": False,
    }


def run(out: Path, *, downloader=request):
    out.mkdir(parents=True, exist_ok=False)
    info = {
        "schema_version": 1, "scope": "tpex_official_delisted_first_ten_rows_only",
        "official_source": URL, "http_method": "POST", "request_params": PARAMS,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "historical_universe_verified": False, "license_verified": False,
        "backtest_enabled": False, "market_data_collected": False,
    }
    try:
        raw, attempts = downloader()
        (out / "first_page_official.json").write_bytes(raw)
        info.update(attempts=attempts, raw_sha256=hashlib.sha256(raw).hexdigest(),
                    raw_bytes=len(raw))
        info.update(summarize(raw))
    except DelistAPIError as exc:
        info.update(state="request_failed", attempts=exc.attempts,
                    error_type=exc.kind, http_status=exc.status)
    except (ValueError, UnicodeError, TypeError) as exc:
        info.update(state="schema_unconfirmed", error_type=type(exc).__name__)
    (out / "manifest.json").write_text(
        json.dumps(info, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("tpex-delisted-rows-output"))
    info = run(parser.parse_args().out)
    print(json.dumps({k: info.get(k) for k in
          ("state", "page_records", "total_count_unverified", "official_headers",
           "attempts", "error_type", "http_status")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
