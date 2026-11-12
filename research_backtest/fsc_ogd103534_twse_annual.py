"""One bounded licensed annual TWSE listing/termination aggregate source, no trading."""
import argparse
import csv
import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

URL = "https://stat.fsc.gov.tw/api/v1/public/datasets/103534/export"
PORTAL = "https://data.gov.tw/dataset/103534"
HEADERS = ("年度", "初次上市_家數", "終止上市_家數")
NORM = ("year", "first_listed_count", "terminated_count")
LIMIT = 8 * 1024 * 1024
TRANSIENT = (408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524)


class DownloadError(Exception):
    def __init__(self, reason, attempts, status=None):
        super().__init__(reason)
        self.reason, self.attempts, self.status = reason, attempts, status


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise DownloadError("redirect_blocked", 1)


def get_one(opener=None, sleep=time.sleep, attempts=5):
    if not 1 <= attempts <= 5:
        raise ValueError("Unbounded request")
    opener = opener or urllib.request.build_opener(NoRedirects).open
    req = urllib.request.Request(URL, headers={
        "User-Agent": "FSC-103534-TWSE-Research/1.0", "Accept": "text/csv"})
    for n in range(1, attempts + 1):
        try:
            with opener(req, timeout=20) as r:
                if hasattr(r, "geturl") and r.geturl() != URL:
                    raise DownloadError("redirect_blocked", n)
                data = r.read(LIMIT + 1)
            if len(data) > LIMIT:
                raise DownloadError("source_too_large", n)
            return data, n
        except urllib.error.HTTPError as e:
            if e.code not in TRANSIENT or n == attempts:
                raise DownloadError("http_error", n, e.code) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if n == attempts:
                raise DownloadError("network_retry_exhausted", n) from e
        sleep(min(30, 2 ** n))
    raise AssertionError("unreachable")


def annual_year(s):
    m = re.fullmatch(r"(\d{2,4})(?:年(?:度)?)?", str(s or "").strip())
    if not m:
        raise ValueError("Unexpected source year")
    y = int(m[1])
    if y < 1911:
        y += 1911
    if not 1980 <= y <= 2100:
        raise ValueError("Implausible year")
    return y


def count(s):
    t = str(s or "").strip().replace(",", "").replace("，", "")
    if not t:
        return None
    m = re.fullmatch(r"(\d{1,9})(?:\.0+)?", t)
    if not m:
        raise ValueError("Noninteger/negative source count")
    return int(m[1])


def parse(raw):
    if not raw or len(raw) > LIMIT:
        raise ValueError("Empty or oversized CSV")
    try:
        decoded, encoding = raw.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        decoded, encoding = raw.decode("cp950"), "cp950"
    if decoded.lstrip().lower().startswith(("<html", "<!doctype", "{", "[")):
        raise ValueError("Non-CSV response")
    r = csv.DictReader(io.StringIO(decoded, newline=""))
    old = r.fieldnames or []
    stripped = [str(x).strip().lstrip("\ufeff") for x in old]
    if len(set(stripped)) != len(stripped) or not set(HEADERS).issubset(stripped):
        raise ValueError("Missing or repeated official field")
    m = dict(zip(stripped, old))
    rows, years = [], set()
    for line in r:
        if None in line or len(rows) >= 500:
            raise ValueError("Unbounded or malformed source rows")
        y = annual_year(line[m["年度"]])
        if y in years:
            raise ValueError("Repeated annual year")
        years.add(y)
        rows.append({"year": y, "first_listed_count": count(line[m["初次上市_家數"]]),
                     "terminated_count": count(line[m["終止上市_家數"]])})
    if not rows:
        raise ValueError("No observed years")
    rows.sort(key=lambda x: x["year"])
    first, last = rows[0]["year"], rows[-1]["year"]
    return {
        "state": "annual_aggregate_observed", "encoding": encoding,
        "source_columns": stripped, "observed_years": len(rows),
        "first_year": first, "last_year": last,
        "missing_in_observed_span": [y for y in range(first, last + 1) if y not in years],
        "missing_target_2006_2025": [y for y in range(2006, 2026) if y not in years],
        "unknown_exit_count_years": [x["year"] for x in rows if x["terminated_count"] is None],
        "unknown_first_count_years": [x["year"] for x in rows if x["first_listed_count"] is None],
        "known_exit_count_sum": sum(x["terminated_count"] or 0 for x in rows),
        "known_first_count_sum": sum(x["first_listed_count"] or 0 for x in rows),
        "rows": rows,
        "issuer_history_verified": False, "pit_verified": False,
        "common_share_type_verified": False, "full_backtest_enabled": False,
    }


def run(out, downloader=get_one):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    m = {"schema_version": 1, "dataset_id": "103534", "official_url": URL,
         "portal": PORTAL, "license": "OGDL-Taiwan-1.0",
         "retrieved_utc": datetime.now(timezone.utc).isoformat(),
         "issuer_history_verified": False, "pit_verified": False,
         "common_share_type_verified": False, "full_backtest_enabled": False}
    try:
        raw, n = downloader()
        (out / "original.csv").write_bytes(raw)
        m.update(raw_sha256=hashlib.sha256(raw).hexdigest(), raw_bytes=len(raw),
                 request_attempts=n)
        parsed = parse(raw)
        rows = parsed.pop("rows")
        m.update(parsed)
        with (out / "normalized.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=NORM)
            writer.writeheader()
            writer.writerows(rows)
        normalized = (out / "normalized.csv").read_bytes()
        m.update(normalized_sha256=hashlib.sha256(normalized).hexdigest(),
                 normalized_bytes=len(normalized))
    except DownloadError as e:
        m.update(state="request_failed", error=e.reason,
                 request_attempts=e.attempts, http_status=e.status)
    except (ValueError, UnicodeError, OSError, TypeError) as e:
        m.update(state="schema_unconfirmed", error=type(e).__name__)
    (out / "manifest.json").write_text(
        json.dumps(m, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return m


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="fsc-103534-output")
    m = run(p.parse_args().out)
    print(json.dumps({k: m.get(k) for k in
        ("state", "observed_years", "first_year", "last_year",
         "missing_target_2006_2025", "unknown_exit_count_years", "error", "http_status")},
        ensure_ascii=False))


if __name__ == "__main__":
    main()
