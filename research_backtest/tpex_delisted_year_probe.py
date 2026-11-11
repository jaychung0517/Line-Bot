"""Two bounded official TPEx terminated-listing year-filter API probes.

The site's YA year selector publicly offers a year value and 'ALL';
both are verified in its page-linked tables.js, archived in run #43014663196.
Exactly 2025 and ALL first pages (10 rows max each), no pagination.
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

from research_backtest.tpex_delisted_rows_probe import URL, PAGE, summarize

FILTERS = ("2025", "ALL")
FORM_BASE = {"code": "", "reason": "-1", "response": "json",
             "paging-offset": "0", "paging-size": "10"}
RETRYABLE = frozenset((408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524))
EXPECTED_FIELDS = ("股票代號", "公司名稱", "終止上櫃日期", "終止上櫃原因", "公司資料網址")


class YearProbeError(Exception):
    def __init__(self, kind, attempts, status=None):
        super().__init__(kind)
        self.kind, self.attempts, self.status = kind, attempts, status


def fetch_year(year: str, *, opener=urllib.request.urlopen, sleeper=time.sleep,
               jitter=random.random, max_attempts=5) -> tuple[bytes, int]:
    if year not in FILTERS or not 1 <= max_attempts <= 5:
        raise ValueError("Only approved two 10-record year-filter probes are allowed")
    form = dict(FORM_BASE, date=year)
    req = urllib.request.Request(URL, data=urllib.parse.urlencode(form).encode("ascii"),
        headers={"User-Agent": "TWVolumeTPExDelistedYearQA/1.0",
                 "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                 "Accept": "application/json", "Referer": PAGE}, method="POST")
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(req, timeout=20) as response:
                if hasattr(response, "geturl") and response.geturl() != URL:
                    raise YearProbeError("unapproved_redirect", attempt)
                raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise YearProbeError("oversized_response", attempt)
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE or attempt == max_attempts:
                raise YearProbeError("http_error", attempt, exc.code) from exc
            try:
                after = min(30.0, float(exc.headers.get("Retry-After", 0))) if exc.headers else 0
            except (ValueError, OverflowError):
                after = 0
            sleeper(min(30, max(2 ** attempt, after) + max(0, min(.5, float(jitter())))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise YearProbeError("network_retry_exhausted", attempt) from exc
            sleeper(min(30, 2 ** attempt + max(0, min(.5, float(jitter())))))
    raise AssertionError("Unreachable")


def summarize_year(raw: bytes, filter_name: str) -> dict:
    if filter_name not in FILTERS:
        raise ValueError("Unknown research filter")
    base = summarize(raw)
    obj = json.loads(raw.decode("utf-8-sig"))
    tables = obj.get("tables")
    if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
        raise ValueError("Unsupported actual TPEx response table shape")
    table = tables[0]
    if tuple(table.get("fields", [])) != EXPECTED_FIELDS:
        raise ValueError("Terminated-listing table fields changed")
    total = table.get("totalCount")
    if total is not None and (not isinstance(total, int) or isinstance(total, bool) or total < 0):
        raise ValueError("Unrecognized official server page totalCount")
    rows = table["data"]
    if total is not None and total < len(rows):
        raise ValueError("Official totalCount smaller than first-page result")
    dates = []
    for row in rows:
        code, name, date_string = row[:3]
        if not isinstance(code, str) or not isinstance(name, str) or not name:
            raise ValueError("Unknown official code/name data types")
        if not isinstance(date_string, str):
            raise ValueError("Unknown official ROC date type")
        match = re.fullmatch(r"(\d{2,3})-(\d{2})-(\d{2})", date_string)
        if not match:
            raise ValueError("Unexpected ROC delisting date")
        year, month, day = map(int, match.groups())
        iso = dt.date(year + 1911, month, day).isoformat()
        if filter_name == "2025" and not iso.startswith("2025-"):
            raise ValueError("Year-filter response includes non-2025 delisting")
        dates.append(iso)
    return {**base, "filter": filter_name, "table_total_count_unverified": total,
            "date_preview_iso": dates[:3],
            "observed_first_page_records": len(rows),
            "full_history_verified": False}


def run(out: Path, *, downloader=fetch_year, sleeper=time.sleep) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    manifest = {"schema_version": 1, "scope": "two_official_tpex_first_pages_not_bulk",
                "source": URL, "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "filters": [], "historical_universe_verified": False,
                "listings_and_code_reuse_verified": False, "pit_verified": False,
                "license_verified": False, "backtest_enabled": False}
    for i, name in enumerate(FILTERS):
        rec = {"filter": name, "request_params": dict(FORM_BASE, date=name)}
        try:
            raw, attempts = downloader(name)
            filename = f"{i:02d}_tpex_delisted_{name}.json"
            (out / filename).write_bytes(raw)
            rec.update(raw_file=filename, raw_sha256=hashlib.sha256(raw).hexdigest(),
                       raw_bytes=len(raw), attempts=attempts)
            rec.update(summarize_year(raw, name))
        except YearProbeError as exc:
            rec.update(state="request_failed", error_type=exc.kind,
                       http_status=exc.status, attempts=exc.attempts)
        except (ValueError, UnicodeError, TypeError) as exc:
            rec.update(state="schema_unconfirmed", error_type=type(exc).__name__)
        manifest["filters"].append(rec)
        (out / "year_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        if i + 1 < len(FILTERS):
            sleeper(1.5)
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("tpex-delisted-years-output"))
    manifest = run(p.parse_args().out)
    print(json.dumps({"samples": [
        {k: item.get(k) for k in
         ("filter", "state", "observed_first_page_records",
          "table_total_count_unverified", "date_preview_iso", "http_status",
          "error_type", "attempts")}
        for item in manifest["filters"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
