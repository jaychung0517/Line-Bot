"""Fixed-resource government OGD #11394 TPEx listing APPLICATION history probe.

The official portal explicitly licenses the linked ONE UTF-8 CSV. This is
NOT a delisting endpoint, issuer census, proof of actual executed first trade,
or license to crawl TPEx pages. 403/404 stop without workarounds.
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
from collections import Counter
from pathlib import Path

DATASET = "11394"
PORTAL = "https://data.gov.tw/dataset/11394"
URL = ("https://www.tpex.org.tw/web/regular_emerging/apply_schedule/"
       "applicant/applicant_companies_download_UTF-8.php?l=zh-tw&y=ALL")
MAX_BYTES = 8 * 1024 * 1024
RETRYABLE = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
FIELDS = (
    "venue", "security_code", "company_name", "application_date",
    "source_reported_first_otc_trade_date", "source_note",
    "listed_status_confirmed", "historical_member_interval_confirmed",
    "ordinary_share_confirmed", "pit_known_at_application_confirmed",
)
REQUIRED = {"股票代號", "公司名稱", "申請日期", "股票上櫃買賣日期", "備註"}
FLAGS = (
    "historical_universe_verified", "historical_issuer_identity_verified",
    "tpex_delisted_covered", "ordinary_equity_verified", "issuer_day_pit_verified",
    "actual_first_session_verified", "full_market_backtest_enabled",
)


class ProbeError(Exception):
    def __init__(self, kind, attempt, http_code=None):
        super().__init__(kind)
        self.kind = kind
        self.attempt = attempt
        self.http_code = http_code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProbeError("redirect_not_permitted", 1)


def download(*, opener=None, sleeper=time.sleep, jitter=random.random, max_attempts=5):
    if type(max_attempts) is not int or not 1 <= max_attempts <= 5:
        raise ValueError("Retries must be bounded")
    open_url = opener or urllib.request.build_opener(NoRedirect).open
    req = urllib.request.Request(URL, headers={
        "Accept": "text/csv,text/plain,*/*",
        "User-Agent": "TWVolumeResearch-OGD11394/1.0",
    })
    for n in range(1, max_attempts + 1):
        try:
            with open_url(req, timeout=20) as resp:
                if hasattr(resp, "geturl") and resp.geturl() != URL:
                    raise ProbeError("redirect_not_permitted", n)
                raw = resp.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ProbeError("response_over_limit", n)
            return raw, n
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE or n == max_attempts:
                raise ProbeError("http_error", n, exc.code) from exc
            try:
                after = float(exc.headers.get("Retry-After", 0)) if exc.headers else 0
            except (ValueError, OverflowError):
                after = 0
            sleeper(min(30, max(2 ** n, min(30, max(0, after))) +
                        max(0, min(0.5, jitter()))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if n == max_attempts:
                raise ProbeError("network_retry_exhausted", n) from exc
            sleeper(min(30, 2 ** n + max(0, min(0.5, jitter()))))
    raise AssertionError("Unreachable")


def parse_date(value):
    value = str(value or "").strip()
    if value in {"", "-", "--", "---", "待定", "尚未確定", "未定"}:
        return None
    m = re.fullmatch(r"(\d{2,4})[./年-](\d{1,2})[./月-](\d{1,2})日?", value)
    if m is None:
        m = re.fullmatch(r"(\d{3,4})(\d{2})(\d{2})", value)
    if m is None:
        raise ValueError("Unknown source date format")
    y, mo, d = map(int, m.groups())
    if y < 1911:
        y += 1911
    date = dt.date(y, mo, d)
    if not 1970 <= date.year <= 2100:
        raise ValueError("Source date outside allowed range")
    return date.isoformat()


def parse(raw):
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
        raise ValueError("Missing/invalid source bytes")
    try:
        text, encoding = raw.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        # Official endpoint states UTF8. Legacy CP950 can only be an
        # explicitly marked encoding fallback; never lossy decode.
        text, encoding = raw.decode("cp950"), "cp950"
    if text.lstrip().lower().startswith(("<html", "<!doctype", "{", "[")):
        raise ValueError("Official source returned non-CSV response")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = [str(x or "").strip().lstrip("\ufeff") for x in reader.fieldnames or []]
    if len(header) != len(set(header)) or not REQUIRED.issubset(header):
        raise ValueError("Official OGD 11394 header missing/changed")
    mapping = dict(zip(header, reader.fieldnames))
    rows = []
    seen_events = set()
    dated = []
    application_dates = []
    flag_note = 0
    duplicate_codes = Counter()
    for r in reader:
        if None in r or len(rows) >= 10000:
            raise ValueError("Truncated/oversized official records")
        code = str(r[mapping["股票代號"]] or "").strip()
        name = str(r[mapping["公司名稱"]] or "").strip()
        if not re.fullmatch(r"[0-9A-Za-z]{4,8}", code) or not name:
            raise ValueError("Unexpected application company code/name")
        app = parse_date(r[mapping["申請日期"]])
        trade = parse_date(r[mapping["股票上櫃買賣日期"]])
        note = str(r[mapping["備註"]] or "").strip()
        key = (code, app, name)
        if key in seen_events:
            raise ValueError("Duplicate code/app-date/name source event")
        seen_events.add(key)
        duplicate_codes[code] += 1
        flag_note += bool(re.search("撤回|撤銷|終止審議|退件", note))
        if app:
            application_dates.append(app)
        if trade:
            dated.append(trade)
        rows.append({
            "venue": "TPEX", "security_code": code, "company_name": name,
            "application_date": app,
            "source_reported_first_otc_trade_date": trade,
            "source_note": note,
            "listed_status_confirmed": False,
            "historical_member_interval_confirmed": False,
            "ordinary_share_confirmed": False,
            "pit_known_at_application_confirmed": False,
        })
    if not rows:
        raise ValueError("Official application source is empty")
    rows.sort(key=lambda x: (
        x["application_date"] or "9999-12-31", x["security_code"],
        x["company_name"]))
    years = dict(sorted(Counter(day[:4] for day in dated).items()))
    return {
        "state": "licensed_tpex_application_source_observed",
        "encoding": encoding, "headers": header,
        "rows_observed": len(rows), "distinct_code_strings": len(duplicate_codes),
        "codes_with_multiple_application_events": sum(n > 1 for n in duplicate_codes.values()),
        "dated_application_rows": len(application_dates),
        "missing_application_date_rows": len(rows) - len(application_dates),
        "rows_with_reported_trading_date": len(dated),
        "rows_missing_reported_trading_date": len(rows) - len(dated),
        "withdrawal_related_note_rows": flag_note,
        "oldest_application_date": min(application_dates) if application_dates else None,
        "latest_application_date": max(application_dates) if application_dates else None,
        "oldest_reported_trading_date": min(dated) if dated else None,
        "latest_reported_trading_date": max(dated) if dated else None,
        "reported_trade_year_counts": years,
        "years_2006_2025_without_recorded_trading_day": [
            y for y in range(2006, 2026) if str(y) not in years],
        "application_is_not_listing": True,
        "reporting_date_does_not_prove_first_tradable_session": True,
        "scope": "one_portal_linked_csv_not_complete_historical_tpex_issuer_universe",
        **{key: False for key in FLAGS},
        "rows": rows,
    }


def run(out, *, downloader=download):
    out.mkdir(parents=True, exist_ok=False)
    result = {
        "schema_version": 1, "dataset_id": DATASET,
        "government_portal": PORTAL, "official_csv_url": URL,
        "portal_license": "OGDL-Taiwan-1.0",
        "retrieved_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        **{key: False for key in FLAGS},
    }
    try:
        raw, n = downloader()
        (out / "original.csv").write_bytes(raw)
        result.update(attempts=n, original_sha256=hashlib.sha256(raw).hexdigest(),
                      original_bytes=len(raw))
        p = parse(raw)
        rows = p.pop("rows")
        result.update(p)
        with (out / "normalized.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        b = (out / "normalized.csv").read_bytes()
        result.update(normalized_sha256=hashlib.sha256(b).hexdigest(),
                      normalized_bytes=len(b))
    except ProbeError as exc:
        result.update(state="request_failed", attempts=exc.attempt,
                      error_type=exc.kind, http_status=exc.http_code)
    except (ValueError, UnicodeError, TypeError, KeyError, OSError) as exc:
        result.update(state="schema_unverified", error_type=type(exc).__name__)
    (out / "manifest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("tpex-11394-output"))
    result = run(p.parse_args().out)
    print(json.dumps({key: result.get(key) for key in (
        "state", "rows_observed", "distinct_code_strings",
        "rows_with_reported_trading_date", "rows_missing_reported_trading_date",
        "oldest_reported_trading_date", "latest_reported_trading_date",
        "years_2006_2025_without_recorded_trading_day", "http_status",
        "error_type", "attempts")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
