"""Bounded five-page TPEx delisting coverage-depth sampling, no full crawl.

Uses an independently verified official ALL first-page POST response to select
four additional offsets (25/50/75/100% of its server-reported total). Stops
on inconsistent count/schema. No other pages, tickers, years, or trading.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from research_backtest.tpex_delisted_rows_probe import URL, PAGE
from research_backtest.tpex_delisted_year_probe import (
    FORM_BASE, EXPECTED_FIELDS, summarize_year,
)

RETRYABLE = frozenset((408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524))
MAX_BODY = 3 * 1024 * 1024
MAX_FIRST_PAGE_COUNT = 20000


class PageError(Exception):
    def __init__(self, kind, attempts, status=None):
        super().__init__(kind)
        self.kind, self.attempts, self.status = kind, attempts, status


def sample_offsets(total: int) -> tuple[int, ...]:
    if not isinstance(total, int) or isinstance(total, bool) or not 1 <= total <= MAX_FIRST_PAGE_COUNT:
        raise ValueError("Unverified official total outside safe page sampling bounds")
    return tuple(dict.fromkeys(
        int((total - 1) * f) // 10 * 10
        for f in (0.0, 0.25, 0.5, 0.75, 1.0)
    ))


def fetch_offset(offset: int, *, opener=urllib.request.urlopen,
                 sleeper=time.sleep, jitter=random.random, max_attempts=5) -> tuple[bytes, int]:
    if (not isinstance(offset, int) or isinstance(offset, bool)
            or offset < 0 or offset > MAX_FIRST_PAGE_COUNT
            or offset % 10 or not 1 <= max_attempts <= 5):
        raise ValueError("Invalid official 10-row pagination offset")
    params = dict(FORM_BASE, date="ALL", **{"paging-offset": str(offset)})
    request = urllib.request.Request(URL,
        data=urllib.parse.urlencode(params).encode("ascii"),
        headers={"Accept": "application/json",
                 "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                 "Referer": PAGE,
                 "User-Agent": "TWVolumeTPExDelistedDepth/1.0"},
        method="POST")
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(request, timeout=20) as resp:
                if hasattr(resp, "geturl") and resp.geturl() != URL:
                    raise PageError("unapproved_redirect", attempt)
                raw = resp.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                raise PageError("oversized_response", attempt)
            return raw, attempt
        except urllib.error.HTTPError as e:
            if e.code not in RETRYABLE or attempt == max_attempts:
                raise PageError("http_error", attempt, e.code) from e
            try:
                after = min(30, float(e.headers.get("Retry-After", 0))) if e.headers else 0
            except (ValueError, OverflowError):
                after = 0
            sleeper(min(30, max(2 ** attempt, after) + max(0, min(.5, float(jitter())))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == max_attempts:
                raise PageError("network_retry_exhausted", attempt) from e
            sleeper(min(30, 2 ** attempt + max(0, min(.5, float(jitter())))))
    raise AssertionError("Unreachable")


def describe(raw: bytes) -> dict:
    summary = summarize_year(raw, "ALL")
    obj = json.loads(raw.decode("utf-8-sig"))
    table = obj["tables"][0]
    if tuple(table.get("fields", [])) != EXPECTED_FIELDS:
        raise ValueError("Unexpected official termination table fields")
    total = table.get("totalCount")
    if not isinstance(total, int) or isinstance(total, bool):
        raise ValueError("Official pagination totalCount missing")
    sample_offsets(total)
    all_days = []
    for row in table["data"]:
        date_text = row[2]
        match = re.fullmatch(r"(\d{2,3})-(\d{2})-(\d{2})", date_text)
        if not match:
            raise ValueError("Unrecognized official ROC termination date")
        y, m, d = (int(v) for v in match.groups())
        day = dt.date(y + 1911, m, d).isoformat()
        all_days.append(day)
    return {"state": summary["state"], "records_on_page": len(table["data"]),
            "reported_total_count_unverified": total,
            "min_sample_date": min(all_days) if all_days else None,
            "max_sample_date": max(all_days) if all_days else None,
            "dates_iso": all_days,
            "historical_membership_verified": False}


def run(out: Path, *, downloader=fetch_offset, sleeper=time.sleep) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    record = {
        "schema_version": 1, "scope": "five_depth_pages_not_complete_tpex",
        "official_post_url": URL, "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "report_total_count_unverified": None,
        "planned_offsets": [], "observations": [],
        "full_pagination_completed": False, "historical_membership_verified": False,
        "issuer_type_verified": False, "point_in_time_verified": False,
        "data_license_verified": False, "real_market_backtest_enabled": False,
    }
    pending = (0,)
    for i in range(5):
        if i >= len(pending):
            break
        offset = pending[i]
        entry = {"offset": offset, "http_method": "POST",
                 "request_params": dict(FORM_BASE, date="ALL", **{"paging-offset": str(offset)})}
        try:
            raw, attempts = downloader(offset)
            filename = f"{i:02d}_offset_{offset:05d}.json"
            (out / filename).write_bytes(raw)
            entry.update(attempts=attempts, raw_file=filename,
                         raw_sha256=hashlib.sha256(raw).hexdigest(),
                         raw_bytes=len(raw))
            entry.update(describe(raw))
            if i == 0:
                total = entry["reported_total_count_unverified"]
                pending = sample_offsets(total)
                record["planned_offsets"] = list(pending)
                record["report_total_count_unverified"] = total
            elif entry["reported_total_count_unverified"] != record["report_total_count_unverified"]:
                raise ValueError("Official totalCount changed during bounded sampling")
        except PageError as exc:
            entry.update(state="request_failed", attempts=exc.attempts,
                         error_type=exc.kind, http_status=exc.status)
        except (UnicodeError, ValueError, TypeError) as exc:
            entry.update(state="schema_unconfirmed", error_type=type(exc).__name__)
        record["observations"].append(entry)
        (out / "depth_manifest.json").write_text(
            json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        if entry.get("state") not in ("page_rows_observed", "no_rows_unverified"):
            break
        if i + 1 < len(pending):
            sleeper(1.5)
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("tpex-delisted-depth-output"))
    r = run(p.parse_args().out)
    print(json.dumps({"total_count_unverified": r["report_total_count_unverified"],
          "offsets": r["planned_offsets"],
          "sample_pages": [{k: e.get(k) for k in
                            ("offset", "state", "records_on_page", "min_sample_date",
                             "max_sample_date", "attempts", "http_status", "error_type")}
                          for e in r["observations"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
