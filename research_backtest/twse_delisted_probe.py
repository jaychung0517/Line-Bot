"""Official TWSE historical delisting list: ex-post universe evidence only.

Never use these announcements as T-day features or infer that a code was an
ordinary share throughout its history. No trading, production or paid feeds.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
import random
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://www.twse.com.tw/company/suspendListingCsvAndHtml?lang=zh&startYear=&type=html"
RETRYABLE = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
FIELDNAMES = ("market", "stock_id", "company_name", "delisted_date",
              "security_type_verified", "known_at_event_time")


class ProbeError(Exception):
    def __init__(self, category, attempts, code=None):
        super().__init__(category)
        self.category, self.attempts, self.code = category, attempts, code


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.table, self.row, self.cell = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == "table" and self.table is None:
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            self.cell = []

    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None:
            self.row.append(re.sub(r"\s+", "", "".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def roc_to_iso(value: str) -> str:
    m = re.fullmatch(r"(\d{2,4})年(\d{1,2})月(\d{1,2})日", value.strip())
    if not m:
        raise ValueError("Invalid official delisting date")
    y, mo, d = map(int, m.groups())
    return dt.date(y + 1911 if y < 1911 else y, mo, d).isoformat()


def parse_html(raw: bytes) -> list[dict]:
    p = _Tables()
    p.feed(raw.decode("utf-8-sig"))
    headers = ("終止上市日期", "公司名稱", "上市編號")
    matches = []
    for table in p.tables:
        for i, row in enumerate(table):
            if all(h in row for h in headers):
                matches.append((table[i + 1:], [row.index(h) for h in headers]))
                break
    if len(matches) != 1:
        raise ValueError("TWSE delisting table missing or ambiguous")
    rows, indexes = matches[0]
    if not rows:
        raise ValueError("TWSE delisting table is empty")
    items, seen = [], set()
    for row in rows:
        if len(row) <= max(indexes):
            raise ValueError("Truncated delisting record")
        day = roc_to_iso(row[indexes[0]])
        name, code = row[indexes[1]], row[indexes[2]]
        if not name or not re.fullmatch(r"\d{3,6}", code):
            raise ValueError("Unrecognized delisted security code/name")
        if (code, day) in seen:
            raise ValueError("Duplicate delisting identity/date")
        seen.add((code, day))
        items.append({"market": "twse", "stock_id": code, "company_name": name,
                      "delisted_date": day, "security_type_verified": False,
                      "known_at_event_time": False})
    return sorted(items, key=lambda x: (x["delisted_date"], x["stock_id"]))


def download(*, opener=urllib.request.urlopen, sleeper=time.sleep,
             jitter=random.random, max_attempts: int = 5) -> tuple[bytes, int]:
    if not 1 <= max_attempts <= 5:
        raise ValueError("Unbounded retry count")
    request = urllib.request.Request(URL, headers={
        "Accept": "text/html", "User-Agent": "TWVolumeDelistedUniverse/1.0"})
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(request, timeout=20) as response:
                if hasattr(response, "geturl") and response.geturl() != URL:
                    raise ProbeError("unapproved_redirect", attempt)
                raw = response.read(6 * 1024 * 1024 + 1)
            if len(raw) > 6 * 1024 * 1024:
                raise ProbeError("oversized_response", attempt)
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE or attempt == max_attempts:
                raise ProbeError("http_error", attempt, exc.code) from exc
            try:
                retry_after = float(exc.headers.get("Retry-After", 0)) if exc.headers else 0
            except (ValueError, OverflowError):
                retry_after = 0
            sleeper(min(30.0, max(2 ** attempt, min(30, retry_after)) + max(0, min(.5, jitter()))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise ProbeError("network_retry_exhausted", attempt) from exc
            sleeper(min(30.0, 2 ** attempt + max(0, min(.5, jitter()))))
    raise AssertionError("Retry bound failed")


def run(out: Path, *, downloader=download) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    record = {
        "schema_version": 1, "scope": "twse_delisting_ex_post_reconnaissance",
        "source_url": URL, "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "historical_membership_verified": False, "tpex_delist_covered": False,
        "ordinary_equity_verified": False, "pit_entry_safe": False, "backtest_enabled": False}
    try:
        raw, attempts = downloader()
        (out / "raw_twse_delist.html").write_bytes(raw)
        record.update(attempts=attempts, raw_sha256=hashlib.sha256(raw).hexdigest(),
                      raw_bytes=len(raw))
        observations = parse_html(raw)
        with (out / "delisted_observations.csv").open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDNAMES)
            writer.writeheader()
            writer.writerows(observations)
        csv_raw = (out / "delisted_observations.csv").read_bytes()
        counts = {}
        for row in observations:
            yr = row["delisted_date"][:4]
            counts[yr] = counts.get(yr, 0) + 1
        record.update(state="observed", observations=len(observations),
                      years=counts, oldest_date=observations[0]["delisted_date"],
                      latest_date=max(x["delisted_date"] for x in observations),
                      csv_sha256=hashlib.sha256(csv_raw).hexdigest(),
                      csv_bytes=len(csv_raw))
    except ProbeError as exc:
        record.update(state="request_failed", attempts=exc.attempts,
                      error_type=exc.category, http_code=exc.code)
    except (ValueError, UnicodeError, TypeError) as exc:
        record.update(state="schema_failed", error_type=type(exc).__name__)
    (out / "manifest.json").write_text(json.dumps(record, ensure_ascii=False,
                                sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("twse-delisting-output"))
    r = run(parser.parse_args().out)
    print(json.dumps({k: r.get(k) for k in
          ("state", "observations", "oldest_date", "latest_date", "attempts", "error_type")},
          ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
