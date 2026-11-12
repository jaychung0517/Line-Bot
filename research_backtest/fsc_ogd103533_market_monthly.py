"""One government-licensed FSC #103533 dual-market monthly COUNT resource.

Not a historical issuer universe or daily price dataset. No trading.
"""
import argparse
import csv
import hashlib
import io
import json
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from research_backtest.fsc_ogd103534_twse_annual import count
from research_backtest.fsc_ogd103536_monthly_exits import month_iso

DATASET = "103533"
PORTAL = "https://data.gov.tw/dataset/103533"
URL = "https://stat.fsc.gov.tw/api/v1/public/datasets/103533/export"
FIELDS = ("month", "twse_count", "tpex_count")
MAX_SIZE = 8 * 1024 * 1024
TRANSIENT = (408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524)
FLAGS = ("issuer_intervals_verified", "ordinary_stock_verified",
         "pit_publication_verified", "daily_prices_verified",
         "full_backtest_enabled")


class ResourceError(Exception):
    def __init__(self, kind, attempts, http_code=None):
        super().__init__(kind)
        self.kind, self.attempts, self.http_code = kind, attempts, http_code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ResourceError("redirect_blocked", 1)


def fetch_one(opener=None, sleeper=time.sleep, jitter=random.random, attempts=5):
    if type(attempts) is not int or not 1 <= attempts <= 5:
        raise ValueError("Request bound must be 1..5")
    opener = opener or urllib.request.build_opener(NoRedirect).open
    req = urllib.request.Request(URL, headers={
        "User-Agent": "TWVolume-FSC103533/1.0", "Accept": "text/csv,*/*"})
    for n in range(1, attempts + 1):
        try:
            with opener(req, timeout=20) as resp:
                if hasattr(resp, "geturl") and resp.geturl() != URL:
                    raise ResourceError("unexpected_redirect", n)
                raw = resp.read(MAX_SIZE + 1)
            if len(raw) > MAX_SIZE:
                raise ResourceError("response_exceeds_limit", n)
            return raw, n
        except urllib.error.HTTPError as e:
            if e.code not in TRANSIENT or n == attempts:
                raise ResourceError("http_error", n, e.code) from e
            sleeper(min(30, 2 ** n + max(0, min(.5, float(jitter())))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if n == attempts:
                raise ResourceError("network_retries_exhausted", n) from e
            sleeper(min(30, 2 ** n + max(0, min(.5, float(jitter())))))
    raise AssertionError("Request retry bound violated")


def parse(raw):
    if not raw or len(raw) > MAX_SIZE:
        raise ValueError("Empty or oversized file")
    try:
        content, encoding = raw.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        content, encoding = raw.decode("cp950"), "cp950"
    if content.lstrip().lower().startswith(("<html", "<!doctype", "{", "[")):
        raise ValueError("Not an official CSV")
    reader = csv.DictReader(io.StringIO(content, newline=""))
    original = reader.fieldnames or []
    keys = [str(k).strip().lstrip("\ufeff") for k in original]
    expected = ("年月", "上市家數", "上櫃家數")
    if len(set(keys)) != len(keys) or not set(expected).issubset(keys):
        raise ValueError("Required official schema not found")
    mapping = dict(zip(keys, original))
    rows = []
    seen = set()
    for entry in reader:
        if None in entry or len(rows) >= 5000:
            raise ValueError("Malformed or too many observations")
        month = month_iso(entry[mapping["年月"]])
        if month in seen:
            raise ValueError("Duplicate source year/month")
        seen.add(month)
        rows.append({
            "month": month,
            "twse_count": count(entry[mapping["上市家數"]]),
            "tpex_count": count(entry[mapping["上櫃家數"]]),
        })
    if not rows:
        raise ValueError("No observed monthly counts")
    rows.sort(key=lambda x: x["month"])
    first, last = rows[0]["month"], rows[-1]["month"]
    span = 12 * (int(last[:4]) - int(first[:4])) + int(last[5:]) - int(first[5:]) + 1
    years = {}
    for row in rows:
        y = row["month"][:4]
        a = years.setdefault(y, {"observed_months": 0, "twse_known": 0, "tpex_known": 0})
        a["observed_months"] += 1
        a["twse_known"] += row["twse_count"] is not None
        a["tpex_known"] += row["tpex_count"] is not None
    return {
        "state": "market_monthly_count_observed",
        "encoding": encoding, "source_headers": keys,
        "observed_months": len(rows), "first_month": first, "last_month": last,
        "missing_months_inside_span": span - len(rows),
        "years_2006_2025_without_full_12_months": [
            y for y in range(2006, 2026)
            if years.get(str(y), {}).get("observed_months", 0) != 12],
        "twse_count_unknown_months": sum(r["twse_count"] is None for r in rows),
        "tpex_count_unknown_months": sum(r["tpex_count"] is None for r in rows),
        "yearly_source_coverage": dict(sorted(years.items())),
        "rows": rows, **{k: False for k in FLAGS},
    }


def run(out, downloader=fetch_one):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    m = {"schema_version": 1, "dataset_id": DATASET,
         "portal": PORTAL, "source_url": URL, "license": "OGDL-Taiwan-1.0",
         "collected_at_utc": datetime.now(timezone.utc).isoformat(),
         **{k: False for k in FLAGS}}
    try:
        raw, n = downloader()
        (out / "original.csv").write_bytes(raw)
        m.update(raw_sha256=hashlib.sha256(raw).hexdigest(),
                 raw_bytes=len(raw), attempts=n)
        parsed = parse(raw)
        rows = parsed.pop("rows")
        m.update(parsed)
        with (out / "normalized.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        content = (out / "normalized.csv").read_bytes()
        m.update(normalized_sha256=hashlib.sha256(content).hexdigest(),
                 normalized_bytes=len(content))
    except ResourceError as e:
        m.update(state="request_failed", attempts=e.attempts, reason=e.kind,
                 http_code=e.http_code)
    except (ValueError, TypeError, UnicodeError, KeyError, OSError) as e:
        m.update(state="schema_unverified", reason=type(e).__name__)
    (out / "manifest.json").write_text(
        json.dumps(m, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return m


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, default=Path("fsc-103533-output"))
    r = run(a.parse_args().out)
    print(json.dumps({k: r.get(k) for k in (
        "state", "observed_months", "first_month", "last_month",
        "missing_months_inside_span", "years_2006_2025_without_full_12_months",
        "twse_count_unknown_months", "tpex_count_unknown_months",
        "reason", "http_code")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
