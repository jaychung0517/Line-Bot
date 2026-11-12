"""One licensed TWSE #11542 *recent* listing-date resource.

NOT a retrospective all-issuer census or proof of a first actual trade.
Only the exact Government Open Data Portal linked CSV may be downloaded;
no wide listing query, trading, accounts, or restricted TPEx site requests.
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

PORTAL = "https://data.gov.tw/dataset/11542"
URL = "https://www.twse.com.tw/company/newlisting?response=open_data"
REQUIRED = ("公司代號", "公司簡稱", "股票上市買賣日期")
FIELDS = ("market", "security_code", "company_short_name", "reported_first_trade_date",
          "ordinary_share_verified", "issuer_history_verified", "known_at_date_verified")
LIMIT = 8 * 1024 * 1024
RETRYABLE = frozenset((408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524))
FLAGS = ("historical_universe_verified", "ordinary_share_verified",
         "company_lifecycle_verified", "pit_observed_verified",
         "first_trade_confirmed", "tpex_history_verified", "backtest_enabled")


class SourceError(Exception):
    def __init__(self, kind, attempts, http_code=None):
        super().__init__(kind)
        self.kind, self.attempts, self.http_code = kind, attempts, http_code


class BlockRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SourceError("redirect_blocked", 1)


def download(*, opener=None, sleeper=time.sleep, jitter=random.random, max_attempts=5):
    if type(max_attempts) is not int or not 1 <= max_attempts <= 5:
        raise ValueError("Unexpected unbounded retry")
    opener = opener or urllib.request.build_opener(BlockRedirect).open
    req = urllib.request.Request(URL, headers={
        "Accept": "text/csv,text/plain,*/*",
        "User-Agent": "TWVolume-Research-OGD11542/1.0",
    })
    for n in range(1, max_attempts + 1):
        try:
            with opener(req, timeout=20) as response:
                if hasattr(response, "geturl") and response.geturl() != URL:
                    raise SourceError("redirect_blocked", n)
                raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise SourceError("oversize_csv", n)
            return raw, n
        except urllib.error.HTTPError as e:
            if e.code not in RETRYABLE or n == max_attempts:
                raise SourceError("http_error", n, e.code) from e
            try:
                after = min(30, max(0, float(e.headers.get("Retry-After", 0)))) if e.headers else 0
            except (ValueError, OverflowError):
                after = 0
            sleeper(min(30, max(2 ** n, after) + max(0, min(.5, jitter()))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if n == max_attempts:
                raise SourceError("network_exhausted", n) from e
            sleeper(min(30, 2 ** n + max(0, min(.5, jitter()))))
    raise AssertionError("bounded downloader loop failed")


def date_iso(text):
    s = str(text or "").strip()
    if s in ("", "-", "--", "---", "待定", "尚未確定"):
        return None
    m = re.fullmatch(r"(\d{2,4})[/.年-](\d{1,2})[/.月-](\d{1,2})日?", s)
    if not m:
        m = re.fullmatch(r"(\d{3,4})(\d{2})(\d{2})", s)
    if not m:
        raise ValueError("Unexpected first-trade date source format")
    year, month, day = (int(x) for x in m.groups())
    if year < 1911:
        year += 1911
    date = dt.date(year, month, day)
    if not 1970 <= date.year <= 2100:
        raise ValueError("Listing date out of conservative source bounds")
    return date.isoformat()


def parse(raw):
    if not raw or len(raw) > LIMIT:
        raise ValueError("Empty or oversize official CSV")
    try:
        content, encoding = raw.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        content, encoding = raw.decode("cp950"), "cp950"
    if content.lstrip().lower().startswith(("<html", "<!doctype", "{", "[")):
        raise ValueError("CSV expected, got HTML/JSON")
    reader = csv.DictReader(io.StringIO(content, newline=""))
    names = reader.fieldnames or []
    cleaned = [str(x).strip().lstrip("\ufeff") for x in names]
    if len(cleaned) != len(set(cleaned)) or not set(REQUIRED).issubset(cleaned):
        raise ValueError("Unknown/duplicate official listing columns")
    indexes = dict(zip(cleaned, names))
    rows, seen = [], set()
    for row in reader:
        if None in row or len(rows) >= 10000:
            raise ValueError("Official source record malformed/unbounded")
        code = str(row[indexes["公司代號"]] or "").strip()
        company = str(row[indexes["公司簡稱"]] or "").strip()
        if not re.fullmatch(r"\d{4,6}", code) or not company:
            raise ValueError("Missing company code/name")
        day = date_iso(row[indexes["股票上市買賣日期"]])
        key = (code, day)
        if key in seen:
            raise ValueError("Duplicate company code and listing-day in source")
        seen.add(key)
        rows.append({
            "market": "twse", "security_code": code,
            "company_short_name": company, "reported_first_trade_date": day,
            "ordinary_share_verified": False, "issuer_history_verified": False,
            "known_at_date_verified": False,
        })
    if not rows:
        raise ValueError("No listing source entries")
    rows.sort(key=lambda x: (x["reported_first_trade_date"] or "9999-12-31",
                             x["security_code"], x["company_short_name"]))
    dated = [x for x in rows if x["reported_first_trade_date"] is not None]
    years = dict(sorted(Counter(x["reported_first_trade_date"][:4] for x in dated).items()))
    observed_years = {int(y) for y in years}
    return {
        "state": "recent_listings_observed", "encoding": encoding,
        "original_headers": cleaned, "observations": len(rows),
        "unique_code_strings": len({x["security_code"] for x in rows}),
        "dated_rows": len(dated), "unknown_first_trade_rows": len(rows) - len(dated),
        "oldest_reported_trade_date": (dated[0]["reported_first_trade_date"] if dated else None),
        "latest_reported_trade_date": (dated[-1]["reported_first_trade_date"] if dated else None),
        "year_counts": years,
        "years_2006_2025_without_a_row": [y for y in range(2006, 2026)
                                           if y not in observed_years],
        "listing_date_semantics": "retrospective source-reported, not confirmed first actual trading date",
        "scope": "one_recent_listed_source_not_all_historical_issuers",
        **{k: False for k in FLAGS},
        "rows": rows,
    }


def run(out, *, downloader=download):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    m = {
        "schema_version": 1, "source_dataset": "11542", "license": "OGDL-Taiwan-1.0",
        "portal": PORTAL, "source_url": URL,
        "retrieved_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        **{k: False for k in FLAGS},
    }
    try:
        raw, attempts = downloader()
        (out / "original.csv").write_bytes(raw)
        m.update(original_sha256=hashlib.sha256(raw).hexdigest(), original_bytes=len(raw),
                 attempts=attempts)
        parsed = parse(raw)
        rows = parsed.pop("rows")
        m.update(parsed)
        with (out / "normalized.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        normalized = (out / "normalized.csv").read_bytes()
        m.update(normalized_sha256=hashlib.sha256(normalized).hexdigest(),
                 normalized_bytes=len(normalized))
    except SourceError as e:
        m.update(state="request_failed", attempts=e.attempts,
                 reason=e.kind, http_code=e.http_code)
    except (ValueError, UnicodeError, TypeError, OSError, KeyError) as e:
        m.update(state="schema_unverified", reason=type(e).__name__)
    (out / "manifest.json").write_text(
        json.dumps(m, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return m


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("twse-ogd11542-output"))
    m = run(p.parse_args().out)
    print(json.dumps({k: m.get(k) for k in (
        "state", "observations", "dated_rows", "unknown_first_trade_rows",
        "oldest_reported_trade_date", "latest_reported_trade_date",
        "years_2006_2025_without_a_row", "reason", "http_code")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
