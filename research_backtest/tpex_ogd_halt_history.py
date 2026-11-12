"""Official OGD #48665 one-CSV historical halt announcement evidence probe.

This is the exact CSV resource linked on data.gov.tw/dataset/48665, distinct
from the restricted TPEx terminated-listing web query. Never infer a
complete trading suspension census, PIT information, or tradability.
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
from io import StringIO
import json
import random
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

DATASET = "48665"
PORTAL = "https://data.gov.tw/dataset/48665"
URL = "https://www.tpex.org.tw/web/stock/aftertrading/spendi/sprc_result.php?l=zh-tw&o=data"
HEADERS = ("資料日期", "編號", "證券代號", "證券名稱", "暫停交易日期", "暫停交易時間", "恢復交易日期", "恢復交易時間")
RETRYABLE = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
SIZE_LIMIT = 8 * 1024 * 1024


class SourceError(Exception):
    def __init__(self, reason, attempts, status=None):
        super().__init__(reason)
        self.reason, self.attempts, self.status = reason, attempts, status


class StopRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SourceError("unapproved_redirect", 1)


def official_open(req, timeout):
    return urllib.request.build_opener(StopRedirects).open(req, timeout=timeout)


def download(*, opener=official_open, sleeper=time.sleep, jitter=random.random, max_attempts=5):
    if type(max_attempts) is not int or not 1 <= max_attempts <= 5:
        raise ValueError("Only bounded official source requests are allowed")
    req = urllib.request.Request(URL, headers={
        "User-Agent": "TWVolume-OGD48665-Research/1.0",
        "Accept": "text/csv,text/plain,*/*"})
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(req, timeout=20) as response:
                if hasattr(response, "geturl") and response.geturl() != URL:
                    raise SourceError("unapproved_redirect", attempt)
                raw = response.read(SIZE_LIMIT + 1)
            if len(raw) > SIZE_LIMIT:
                raise SourceError("size_limit", attempt)
            return raw, attempt
        except urllib.error.HTTPError as e:
            if e.code not in RETRYABLE or attempt == max_attempts:
                raise SourceError("http_error", attempt, e.code) from e
            try:
                after = min(30, float(e.headers.get("Retry-After", 0))) if e.headers else 0
            except (ValueError, OverflowError):
                after = 0
            sleeper(min(30, max(2 ** attempt, after) + max(0, min(.5, jitter()))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == max_attempts:
                raise SourceError("network_retries_exhausted", attempt) from e
            sleeper(min(30, 2 ** attempt + max(0, min(.5, jitter()))))
    raise AssertionError("Bounded retry exhausted")


def date_iso(value):
    v = str(value or "").strip()
    if not v or v in ("-", "--", "－"):
        return ""
    m = re.fullmatch(r"(\d{2,4})[/-](\d{1,2})[/-](\d{1,2})", v)
    if not m:
        m = re.fullmatch(r"(\d{2,4})年(\d{1,2})月(\d{1,2})日", v)
    if not m:
        raise ValueError("Unapproved ROC/Gregorian date representation")
    year, month, day = map(int, m.groups())
    return dt.date(year + 1911 if year < 1911 else year, month, day).isoformat()


def parse_csv(raw):
    if not raw or len(raw) > SIZE_LIMIT:
        raise ValueError("Empty or oversized source")
    encoding = "utf-8-sig"
    try:
        content = raw.decode(encoding)
    except UnicodeDecodeError:
        encoding = "cp950"
        content = raw.decode(encoding)
    if content.lstrip().lower().startswith(("<html", "<!doctype", "{", "[")):
        raise ValueError("Source is HTML/JSON rather than approved CSV")
    rd = csv.DictReader(StringIO(content, newline=""))
    fields = [str(x).strip().lstrip("\ufeff") for x in (rd.fieldnames or ())]
    if len(set(fields)) != len(fields) or not set(HEADERS).issubset(fields):
        raise ValueError("Unrecognized official suspension CSV headers")
    normalized, missing_resume, invalid_dates, invalid_codes, years = [], 0, 0, 0, {}
    for row in rd:
        if len(normalized) >= 100000 or None in row:
            raise ValueError("Unbounded or malformed source row")
        code = str(row.get("證券代號") or "").strip()
        if not re.fullmatch(r"\d{4,6}", code):
            invalid_codes += 1
        try:
            published = date_iso(row.get("資料日期"))
            suspended = date_iso(row.get("暫停交易日期"))
            resumed = date_iso(row.get("恢復交易日期"))
        except ValueError:
            invalid_dates += 1
            published = suspended = resumed = ""
        if not resumed:
            missing_resume += 1
        if published:
            years[published[:4]] = years.get(published[:4], 0) + 1
        normalized.append({"code": code, "announcement_date_observed": published,
                           "halt_date_observed": suspended,
                           "resume_date_observed": resumed,
                           "halt_time_uninterpreted": str(row.get("暫停交易時間") or "").strip(),
                           "resume_time_uninterpreted": str(row.get("恢復交易時間") or "").strip()})
    if not normalized:
        raise ValueError("Empty CSV does not prove no historical trading halts")
    return {"state": "announcement_rows_observed", "encoding": encoding,
            "headers": fields, "rows": normalized, "row_count": len(normalized),
            "missing_resume_dates": missing_resume,
            "invalid_dates": invalid_dates, "invalid_codes": invalid_codes,
            "announcement_years": years,
            "historical_nontradability_census_verified": False,
            "point_in_time_verified": False}


def run(out, *, downloader=download):
    out.mkdir(parents=True, exist_ok=False)
    m = {"schema_version": 1, "scope": "ogd48665_one_halt_announcement_csv",
         "dataset_id": DATASET, "portal": PORTAL, "source_url": URL,
         "license_from_portal": "OGDL-Taiwan-1.0",
         "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
         "historical_nontradability_census_verified": False,
         "point_in_time_verified": False, "historical_universe_verified": False,
         "real_backtest_enabled": False}
    try:
        raw, attempts = downloader()
        (out / "raw_halt_announcements.csv").write_bytes(raw)
        m.update(attempts=attempts, raw_sha256=hashlib.sha256(raw).hexdigest(), raw_bytes=len(raw))
        parsed = parse_csv(raw)
        rows = parsed.pop("rows")
        m.update(parsed)
        with (out / "normalized_halt_announcements.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        normalized = (out / "normalized_halt_announcements.csv").read_bytes()
        m.update(normalized_sha256=hashlib.sha256(normalized).hexdigest(),
                 normalized_bytes=len(normalized))
    except SourceError as e:
        m.update(state="request_failed", attempts=e.attempts, error_type=e.reason, http_status=e.status)
    except (ValueError, UnicodeError, TypeError, OSError) as e:
        m.update(state="schema_unconfirmed", error_type=type(e).__name__)
    (out / "manifest.json").write_text(json.dumps(m, sort_keys=True, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return m


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("tpex-ogd48665-output"))
    r = run(p.parse_args().out)
    print(json.dumps({k: r.get(k) for k in ("state", "row_count", "announcement_years", "invalid_dates",
          "invalid_codes", "missing_resume_dates", "attempts", "error_type", "http_status")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
