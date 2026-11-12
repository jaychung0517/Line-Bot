"""Single-resource official OGD-1.0 TWSE issuer snapshot reconnaissance.

Dataset 18419 (government data portal) lists a CSV of current TWSE company
details. Licensed resource, NOT time-series membership or point-in-time data.
Do not crawl company profiles, infer identity from code, or run a backtest.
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

DATASET_ID = "18419"
PORTAL = "https://data.gov.tw/dataset/18419"
URL = "https://mopsfin.twse.com.tw/opendata/t187ap03_L.csv"
EXPECTED_HEADERS = ("公司代號", "公司名稱", "營利事業統一編號", "上市日期")
OUTPUT_FIELDS = ("market", "code", "company_name", "company_registration_id",
                 "listed_date_observed", "snapshot_only", "point_in_time_verified")
RETRY_CODES = frozenset((408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524))
MAX_BYTES = 6 * 1024 * 1024


class ResourceError(Exception):
    def __init__(self, kind: str, attempts: int, code: int | None = None):
        super().__init__(kind)
        self.kind, self.attempts, self.code = kind, attempts, code


def download(*, opener=urllib.request.urlopen, sleeper=time.sleep,
             jitter=random.random, max_attempts=5) -> tuple[bytes, int]:
    """Fixed approved public dataset URL; 5 max tries with bounded backoff."""
    if not 1 <= max_attempts <= 5:
        raise ValueError("Unbounded source retries")
    req = urllib.request.Request(URL, headers={
        "Accept": "text/csv,*/*",
        "User-Agent": "TWVolumeResearch-OGD-18419/1.0",
    })
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(req, timeout=20) as resp:
                final = resp.geturl() if hasattr(resp, "geturl") else URL
                if final != URL:
                    raise ResourceError("unapproved_redirect", attempt)
                raw = resp.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ResourceError("response_exceeds_limit", attempt)
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_CODES or attempt == max_attempts:
                raise ResourceError("http_error", attempt, exc.code) from exc
            try:
                wait = min(30, float(exc.headers.get("Retry-After", 0))) if exc.headers else 0
            except (ValueError, OverflowError):
                wait = 0
            sleeper(min(30, max(2 ** attempt, wait) + max(0, min(.5, float(jitter())))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise ResourceError("network_retries_exhausted", attempt) from exc
            sleeper(min(30, 2 ** attempt + max(0, min(.5, float(jitter())))))
    raise AssertionError("Unreachable")


def iso_date(raw: str) -> str | None:
    value = str(raw).strip()
    if not value:
        return None
    match = re.fullmatch(r"(\d{2,4})[/-](\d{1,2})[/-](\d{1,2})", value)
    if not match:
        match = re.fullmatch(r"(\d{2,4})年(\d{1,2})月(\d{1,2})日", value)
    if not match:
        match = re.fullmatch(r"(\d{2,4})(\d{2})(\d{2})", value)
    if not match:
        raise ValueError("Unrecognized ISO or ROC listing date")
    year, month, day = map(int, match.groups())
    if year < 1911:
        year += 1911
    return dt.date(year, month, day).isoformat()


def parse_csv(raw: bytes) -> dict:
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Empty or oversized public CSV")
    encoding = "utf-8-sig"
    try:
        content = raw.decode(encoding)
    except UnicodeDecodeError:
        # Explicitly document legacy encoding instead of lossy replacement.
        encoding = "cp950"
        content = raw.decode(encoding)
    if content.lstrip().lower().startswith(("<html", "<!doctype")):
        raise ValueError("Source returned HTML, not licensed CSV")
    reader = csv.DictReader(io.StringIO(content, newline=""))
    headers = tuple((s or "").strip().lstrip("\ufeff") for s in (reader.fieldnames or ()))
    if len(headers) != len(set(headers)) or not set(EXPECTED_HEADERS).issubset(headers):
        raise ValueError("Missing, duplicate or changed TWSE issuer columns")
    rows = []
    code_seen = set()
    missing_issuer_id = missing_listing_date = bad_listing_date = 0
    invalid_codes = 0
    for raw_row in reader:
        if None in raw_row:
            raise ValueError("Unexpected extra CSV column")
        code = str(raw_row.get("公司代號", "")).strip()
        name = str(raw_row.get("公司名稱", "")).strip()
        if not re.fullmatch(r"\d{4,6}", code) or not name:
            invalid_codes += 1
            continue
        if code in code_seen:
            raise ValueError("Duplicate company code within one snapshot")
        code_seen.add(code)
        issuer = str(raw_row.get("營利事業統一編號", "") or "").strip()
        # 00000000 is a documented placeholder in official foreign/TDR rows,
        # never an issuer identifier suitable for cross-market identity joins.
        if not re.fullmatch(r"\d{8}", issuer) or issuer == "00000000":
            issuer = ""
            missing_issuer_id += 1
        try:
            day = iso_date(raw_row.get("上市日期", "") or "")
        except ValueError:
            bad_listing_date += 1
            day = None
        if day is None:
            missing_listing_date += 1
        rows.append({
            "market": "TWSE", "code": code, "company_name": name,
            "company_registration_id": issuer, "listed_date_observed": day or "",
            "snapshot_only": "True", "point_in_time_verified": "False",
        })
    if not rows:
        raise ValueError("Official issuer snapshot has no usable company rows")
    rows.sort(key=lambda row: row["code"])
    return {
        "state": "issuer_snapshot_observed",
        "encoding": encoding,
        "raw_csv_headers": list(headers),
        "record_count": len(rows), "invalid_codes_or_names": invalid_codes,
        "missing_registration_id": missing_issuer_id,
        "missing_or_invalid_listing_date": missing_listing_date,
        "invalid_listing_date": bad_listing_date,
        "sample_codes": [r["code"] for r in rows[:5]],
        "rows": rows, "pit_member_intervals_verified": False,
        "delisted_company_coverage_verified": False,
        "data_is_current_snapshot_only": True,
    }


def run(out: Path, *, downloader=download) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "schema_version": 1, "scope": "one_licensed_current_twse_company_csv",
        "portal_dataset_id": DATASET_ID, "portal_dataset_url": PORTAL,
        "official_resource": URL, "license_from_dataset_metadata": "OGDL-Taiwan-1.0",
        "collected_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "historical_membership_verified": False, "security_identity_intervals_verified": False,
        "point_in_time_verified": False, "historical_delisted_covered": False,
        "full_market_backtest_enabled": False,
    }
    try:
        raw, attempts = downloader()
        (out / "source_current_twse_issuers.csv").write_bytes(raw)
        report.update(request_attempts=attempts, raw_sha256=hashlib.sha256(raw).hexdigest(),
                      raw_bytes=len(raw))
        parsed = parse_csv(raw)
        rows = parsed.pop("rows")
        report.update(parsed)
        with (out / "normalized_current_issuers.csv").open(
                "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=OUTPUT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        norm = (out / "normalized_current_issuers.csv").read_bytes()
        report.update(normalized_sha256=hashlib.sha256(norm).hexdigest(),
                      normalized_bytes=len(norm))
    except ResourceError as exc:
        report.update(state="request_failed", request_attempts=exc.attempts,
                      error_kind=exc.kind, http_status=exc.code)
    except (ValueError, UnicodeError, TypeError, OSError) as exc:
        report.update(state="schema_unverified", error_kind=type(exc).__name__)
    (out / "manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("twse-ogd-issuer-output"))
    report = run(parser.parse_args().out)
    print(json.dumps({k: report.get(k) for k in (
        "state", "record_count", "encoding", "missing_registration_id",
        "missing_or_invalid_listing_date", "invalid_codes_or_names",
        "request_attempts", "error_kind", "http_status")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
