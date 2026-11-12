"""One explicitly licensed FSC monthly OTC listing/termination-count CSV.

Government open data #103536, official resource linked on portal.
Counts are aggregate, ex-post. They cannot identify a company, define
PIT membership, substitute for a trading calendar, or authorize a full
market backtest. No calls to the restricted TPEx company/deListed website.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import random
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

DATASET = "103536"
PORTAL = "https://data.gov.tw/dataset/103536"
URL = "https://stat.fsc.gov.tw/api/v1/public/datasets/103536/export"
REQUIRED = ("年月", "初次上櫃家次", "終止上櫃家次")
FIELDS = ("month", "first_listed_count", "terminated_count")
MAX_BYTES = 8 * 1024 * 1024
RETRYABLE = frozenset((408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524))


class SourceError(Exception):
    def __init__(self, reason: str, attempts: int, status: int | None = None):
        super().__init__(reason)
        self.reason, self.attempts, self.status = reason, attempts, status


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SourceError("unapproved_redirect", 1)


def official_open(req, timeout):
    return urllib.request.build_opener(NoRedirects).open(req, timeout=timeout)


def download(*, opener=official_open, sleep=time.sleep,
             jitter=random.random, max_attempts=5) -> tuple[bytes, int]:
    if type(max_attempts) is not int or not 1 <= max_attempts <= 5:
        raise ValueError("Only bounded official one-resource download permitted")
    req = urllib.request.Request(URL, headers={
        "User-Agent": "TWVolumeFSC-OGD103536-Research/1.0",
        "Accept": "text/csv,text/plain,*/*",
    })
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(req, timeout=20) as response:
                final = response.geturl() if hasattr(response, "geturl") else URL
                if final != URL:
                    raise SourceError("unapproved_redirect", attempt)
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise SourceError("size_limit", attempt)
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE or attempt == max_attempts:
                raise SourceError("http_error", attempt, exc.code) from exc
            try:
                after = min(30, float(exc.headers.get("Retry-After", 0))) if exc.headers else 0
            except (ValueError, OverflowError):
                after = 0
            sleep(min(30, max(2 ** attempt, after) + max(0, min(.5, float(jitter())))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise SourceError("network_retries_exhausted", attempt) from exc
            sleep(min(30, 2 ** attempt + max(0, min(.5, float(jitter())))))
    raise AssertionError("Bounded retry exhausted")


def month_iso(value: str) -> str:
    s = str(value or "").strip()
    # Explicit ROC/Gregorian YYYYMM, YYYMM, YYYY/MM, YYY年MM月,
    # or a source date YYYY/MM/DD with year/month only retained.
    m = re.fullmatch(r"(\d{2,4})[年/.\-](\d{1,2})(?:[月/.\-](\d{1,2})日?)?月?", s)
    if not m:
        m = re.fullmatch(r"(\d{2,4})(\d{2})", s)
    if not m:
        raise ValueError("Unknown source year/month")
    year, month = int(m[1]), int(m[2])
    if year < 1911:
        year += 1911
    if not 1980 <= year <= 2100:
        raise ValueError("Implausible monthly census year")
    return dt.date(year, month, 1).strftime("%Y-%m")


def nonnegative_int(value: str) -> int:
    x = str(value or "").strip().replace(",", "").replace("，", "")
    # Official FSC export uses integer-looking decimals, e.g. "1.0",
    # but fractional counts must never be truncated.
    match = re.fullmatch(r"(\d{1,9})(?:\.0+)?", x)
    if not match:
        raise ValueError("Missing/noninteger aggregate count")
    return int(match[1])


def parse_csv(raw: bytes) -> dict:
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Empty or oversized official CSV")
    try:
        content = raw.decode("utf-8-sig")
        encoding = "utf-8-sig"
    except UnicodeDecodeError:
        content = raw.decode("cp950")
        encoding = "cp950"
    if content.lstrip().lower().startswith(("<html", "<!doctype", "{", "[")):
        raise ValueError("Expected official CSV, got HTML/JSON")
    reader = csv.DictReader(io.StringIO(content, newline=""))
    original = reader.fieldnames or []
    fields = tuple(str(k).strip().lstrip("\ufeff") for k in original)
    if len(fields) != len(set(fields)) or not set(REQUIRED).issubset(fields):
        raise ValueError("Missing or duplicate official OGD103536 columns")
    mapping = dict(zip(fields, original))
    rows = []
    seen = set()
    for row in reader:
        if None in row or len(rows) >= 5000:
            raise ValueError("Malformed or unbounded monthly census row")
        month = month_iso(row[mapping["年月"]])
        if month in seen:
            raise ValueError("Duplicate reporting month (revisions unresolved)")
        seen.add(month)
        first_raw = str(row[mapping["初次上櫃家次"]] or "").strip()
        exit_raw = str(row[mapping["終止上櫃家次"]] or "").strip()
        # Empty official count = UNKNOWN, never zero. Keep the month and
        # expose missing-field coverage rather than fabricating a count.
        first_count = nonnegative_int(first_raw) if first_raw else None
        exit_count = nonnegative_int(exit_raw) if exit_raw else None
        rows.append({
            "month": month,
            "first_listed_count": first_count,
            "terminated_count": exit_count,
        })
    if not rows:
        raise ValueError("Empty census cannot prove zero historical exits")
    rows.sort(key=lambda x: x["month"])
    first, last = rows[0]["month"], rows[-1]["month"]
    start = int(first[:4]) * 12 + int(first[5:7]) - 1
    end = int(last[:4]) * 12 + int(last[5:7]) - 1
    expected_months_in_observed_span = end - start + 1
    gaps = expected_months_in_observed_span - len(rows)
    if gaps < 0:
        raise ValueError("Impossible negative missing-month count")
    annual = {}
    for row in rows:
        year = row["month"][:4]
        value = annual.setdefault(year, {
            "observed_months": 0, "known_termination_count_months": 0,
            "known_first_listing_count_months": 0, "terminations": 0, "first_listings": 0})
        value["observed_months"] += 1
        if row["terminated_count"] is not None:
            value["known_termination_count_months"] += 1
            value["terminations"] += row["terminated_count"]
        if row["first_listed_count"] is not None:
            value["known_first_listing_count_months"] += 1
            value["first_listings"] += row["first_listed_count"]
    return {
        "state": "monthly_aggregate_observed",
        "encoding": encoding, "source_columns": list(fields),
        "observed_months": len(rows), "first_month": first, "last_month": last,
        "months_in_span": expected_months_in_observed_span,
        "missing_months_in_span": gaps,
        "yearly_observed_counts": dict(sorted(annual.items())),
        "known_termination_count_months": sum(x["terminated_count"] is not None for x in rows),
        "known_first_listing_count_months": sum(x["first_listed_count"] is not None for x in rows),
        "missing_termination_count_months": sum(x["terminated_count"] is None for x in rows),
        "missing_first_listing_count_months": sum(x["first_listed_count"] is None for x in rows),
        # Totals apply ONLY to observed nonblank months, not a complete census.
        "observed_termination_total": sum(x["terminated_count"] or 0 for x in rows),
        "observed_first_listing_total": sum(x["first_listed_count"] or 0 for x in rows),
        "rows": rows,
        "company_level_exit_inventory_verified": False,
        "as_of_publication_time_verified": False,
        "full_historical_months_verified": False,
        "historical_universe_verified": False,
    }


def run(out: Path, *, downloader=download) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "schema_version": 1, "scope": "one_licensed_fsc_ogd103536_monthly_aggregate",
        "dataset_id": DATASET, "portal_url": PORTAL,
        "official_csv_url": URL, "license": "OGDL-Taiwan-1.0",
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "company_level_exit_inventory_verified": False,
        "as_of_publication_time_verified": False,
        "full_historical_months_verified": False,
        "historical_universe_verified": False,
        "real_market_backtest_enabled": False,
    }
    try:
        raw, attempts = downloader()
        (out / "original_fsc_103536.csv").write_bytes(raw)
        report.update(attempts=attempts, raw_sha256=hashlib.sha256(raw).hexdigest(),
                      raw_bytes=len(raw))
        parsed = parse_csv(raw)
        rows = parsed.pop("rows")
        report.update(parsed)
        with (out / "normalized_monthly_exit_counts.csv").open(
                "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        normalized = (out / "normalized_monthly_exit_counts.csv").read_bytes()
        report.update(normalized_sha256=hashlib.sha256(normalized).hexdigest(),
                      normalized_bytes=len(normalized))
    except SourceError as exc:
        report.update(state="request_failed", attempts=exc.attempts,
                      error_kind=exc.reason, http_status=exc.status)
    except (ValueError, TypeError, UnicodeError, OSError) as exc:
        report.update(state="schema_unconfirmed", error_kind=type(exc).__name__)
    (out / "manifest.json").write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                                        encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("fsc-103536-output"))
    m = run(parser.parse_args().out)
    print(json.dumps({k: m.get(k) for k in (
        "state", "observed_months", "first_month", "last_month",
        "missing_months_in_span", "missing_termination_count_months",
        "known_termination_count_months", "observed_termination_total",
        "observed_first_listing_total", "yearly_observed_counts",
        "attempts", "error_kind", "http_status")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
