"""Bounded TPEx terminated-mainboard-listing page reconnaissance.

This source is an official search UI, NOT a proven historical data API.
Do not invent a /www/ API URL or turn page content into historical PIT rows.
"""
from __future__ import annotations

import argparse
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

OFFICIAL_PAGE = "https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html"
MAX_ATTEMPTS = 5
MAX_BYTES = 6 * 1024 * 1024
TIMEOUT = 20
RETRYABLE = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}


class OfficialRequestError(Exception):
    def __init__(self, kind: str, attempts: int, status: int | None = None):
        super().__init__(kind)
        self.kind, self.attempts, self.status = kind, attempts, status


def _delay(attempt: int, retry_after: str | None, jitter) -> float:
    s = float(2 ** attempt)
    if retry_after:
        try:
            s = max(s, min(30.0, float(retry_after)))
        except (ValueError, OverflowError):
            pass
    return min(30.0, s + max(0.0, min(0.5, float(jitter()))))


def download_page(*, opener=urllib.request.urlopen, sleeper=time.sleep,
                  jitter=random.random, max_attempts: int = MAX_ATTEMPTS) -> tuple[bytes, int]:
    if not 1 <= max_attempts <= MAX_ATTEMPTS:
        raise ValueError("Unbounded official source probe is forbidden")
    req = urllib.request.Request(
        OFFICIAL_PAGE, headers={"User-Agent": "TWVolumeTPExDelistingQA/1.0",
                                "Accept": "text/html,application/xhtml+xml"})
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(req, timeout=TIMEOUT) as response:
                final = response.geturl() if hasattr(response, "geturl") else OFFICIAL_PAGE
                if final != OFFICIAL_PAGE:
                    raise OfficialRequestError("unexpected_redirect", attempt)
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise OfficialRequestError("response_too_large", attempt)
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE or attempt == max_attempts:
                raise OfficialRequestError("http_error", attempt, exc.code) from exc
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            sleeper(_delay(attempt, retry_after, jitter))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise OfficialRequestError("network_retry_exhausted", attempt) from exc
            sleeper(_delay(attempt, None, jitter))
    raise AssertionError("Unreachable bounded downloader")


class PageScanner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = False
        self.body_text = []
        self.forms = []
        self._current_form = None
        self.scripts = []
        self.relevant_links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.title = True
        if tag == "form":
            self._current_form = {"action": attrs.get("action", ""), "method": attrs.get("method", ""),
                                  "input_names": []}
        if tag in ("input", "select") and self._current_form is not None:
            name = attrs.get("name")
            if name:
                self._current_form["input_names"].append(name)
        if tag == "script" and attrs.get("src"):
            if len(self.scripts) < 40:
                self.scripts.append(attrs["src"])
        for attr in ("action", "data-url", "data-api"):
            val = attrs.get(attr)
            if val and len(self.relevant_links) < 40:
                self.relevant_links.append({"tag": tag, "attribute": attr, "value": val[:300]})

    def handle_endtag(self, tag):
        if tag == "title":
            self.title = False
        if tag == "form" and self._current_form is not None:
            self.forms.append(self._current_form)
            self._current_form = None

    def handle_data(self, data):
        if data and len(self.body_text) < 5000:
            self.body_text.append(data)


def summarize(raw: bytes) -> dict:
    text = raw.decode("utf-8-sig")
    if not re.search(r"<html\b|<!doctype html", text[:3000], re.IGNORECASE):
        raise ValueError("Official query page is not HTML")
    scanner = PageScanner()
    scanner.feed(text)
    visible = re.sub(r"\s+", "", "".join(scanner.body_text))
    matched = "終止上櫃公司" in visible or "終止上櫃年度" in visible
    if not matched:
        raise ValueError("Official TPEx terminated-listing page marker missing")
    return {
        "state": "official_query_page_observed",
        "page_marker_verified": True,
        "forms": scanner.forms[:15],
        "script_srcs": scanner.scripts,
        "action_hints_not_approved_endpoints": scanner.relevant_links,
        "historical_rows_verified": 0,
        "dynamic_query_api_verified": False,
        "historical_coverage_verified": False,
        "provider_content_is_search_ui_not_universe": True,
    }


def run(out: Path, *, downloader=download_page) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    report = {
        "schema_version": 1, "scope": "tpex_delisted_public_query_page_only",
        "official_url": OFFICIAL_PAGE,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "historic_otc_universe_verified": False, "p_it_verified": False,
        "license_to_bulk_retain_verified": False, "real_market_backtest_enabled": False,
    }
    try:
        raw, attempts = downloader()
        (out / "tpex_delisted_page.html").write_bytes(raw)
        report.update(attempts=attempts, raw_sha256=hashlib.sha256(raw).hexdigest(),
                      raw_bytes=len(raw))
        report.update(summarize(raw))
    except OfficialRequestError as exc:
        report.update(state="request_failed", attempts=exc.attempts,
                      error_type=exc.kind, http_status=exc.status)
    except (ValueError, UnicodeError, TypeError) as exc:
        report.update(state="schema_unconfirmed", error_type=type(exc).__name__)
    (out / "quality_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("tpex-delisting-page-output"))
    report = run(parser.parse_args().out)
    print(json.dumps({k: report.get(k) for k in
          ("state", "attempts", "error_type", "http_status", "forms", "script_srcs",
           "historical_rows_verified")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
