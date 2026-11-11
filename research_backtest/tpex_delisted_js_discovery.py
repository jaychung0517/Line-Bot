"""Read-only official TPEx page-linked JS evidence for API endpoint qualification.

No inferred route is queried. These scripts were observed in the successful
official terminated-listing page artifact (run 43013935293).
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
import urllib.request
from pathlib import Path

ASSETS = (
    ("global", "https://www.tpex.org.tw/rsrc/asset/js/global.js"),
    ("main", "https://www.tpex.org.tw/rsrc/js/main.js"),
    ("tables", "https://www.tpex.org.tw/rsrc/js/tables.js"),
)
CUES = re.compile(r"API_PATTERN|API_BASE|company/deListed|response=json|\$\.(?:ajax|get)|fetch\(|/www/zh-tw|serverPaging", re.I)
RETRIES = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
MAX_SIZE = 3 * 1024 * 1024


class AssetError(Exception):
    def __init__(self, kind, attempts, status=None):
        super().__init__(kind)
        self.kind, self.attempts, self.status = kind, attempts, status


def fetch(asset_url, *, opener=urllib.request.urlopen, sleeper=time.sleep,
          jitter=random.random, max_attempts=5):
    if asset_url not in [u for _, u in ASSETS] or not 1 <= max_attempts <= 5:
        raise ValueError("Asset is not from official pinned source")
    request = urllib.request.Request(asset_url, headers={
        "Accept": "application/javascript,text/javascript,*/*",
        "User-Agent": "TWVolumeTPExDelistingAssetAudit/1.0",
    })
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(request, timeout=20) as response:
                if hasattr(response, "geturl") and response.geturl() != asset_url:
                    raise AssetError("unapproved_redirect", attempt)
                payload = response.read(MAX_SIZE + 1)
            if len(payload) > MAX_SIZE:
                raise AssetError("script_size_limit", attempt)
            return payload, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRIES or attempt == max_attempts:
                raise AssetError("http_error", attempt, exc.code) from exc
            try:
                retry_after = min(30, float(exc.headers.get("Retry-After", 0))) if exc.headers else 0
            except (ValueError, OverflowError):
                retry_after = 0
            sleeper(min(30, max(2**attempt, retry_after) + max(0, min(.5, float(jitter())))))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise AssetError("network_retry_exhausted", attempt) from exc
            sleeper(min(30, 2**attempt + max(0, min(.5, float(jitter())))))
    raise AssertionError("Bounded retry exhausted")


def scan(payload: bytes) -> dict:
    source = payload.decode("utf-8-sig")
    if not source.strip() or source.lstrip().lower().startswith(("<html", "<!doctype")):
        raise ValueError("Expected public JavaScript but received HTML/empty body")
    snippets = []
    for match in CUES.finditer(source):
        if len(snippets) >= 35:
            break
        context = source[max(0, match.start() - 130): match.end() + 170]
        snippets.append(re.sub(r"\s+", " ", context)[:300])
    return {"state": "javascript_observed", "cue_count_preview": len(snippets),
            "cues_unverified_not_approved_routes": snippets,
            "contains_api_pattern": "API_PATTERN" in source,
            "contains_deListed_action": "company/deListed" in source,
            "route_verified": False, "historical_rows_verified": 0}


def run(out: Path, *, downloader=fetch, sleeper=time.sleep):
    out.mkdir(parents=True, exist_ok=False)
    report = {"schema_version": 1, "scope": "tpex_delisted_page_linked_js_only",
              "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "official_query_api_verified": False,
              "historical_universe_verified": False,
              "point_in_time_verified": False,
              "bulk_data_licensed": False,
              "real_market_backtest_enabled": False,
              "scripts": []}
    for index, (label, url) in enumerate(ASSETS):
        entry = {"label": label, "url": url}
        try:
            raw, attempts = downloader(url)
            file = f"{index:02d}_{label}.js"
            (out / file).write_bytes(raw)
            entry.update(attempts=attempts, raw_file=file,
                         raw_sha256=hashlib.sha256(raw).hexdigest(),
                         raw_bytes=len(raw))
            entry.update(scan(raw))
        except AssetError as exc:
            entry.update(state="request_failed", attempts=exc.attempts,
                         error_type=exc.kind, http_status=exc.status)
        except (ValueError, UnicodeError, TypeError) as exc:
            entry.update(state="schema_unconfirmed", error_type=type(exc).__name__)
        report["scripts"].append(entry)
        (out / "js_manifest.json").write_text(
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        if index + 1 < len(ASSETS):
            sleeper(1.5)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("tpex-delisting-js-output"))
    report = run(parser.parse_args().out)
    print(json.dumps({"scripts": [{k: item.get(k) for k in
         ("label", "state", "attempts", "raw_bytes", "contains_api_pattern",
          "cue_count_preview", "http_status", "error_type")}
         for item in report["scripts"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
