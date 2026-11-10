"""Isolated, bounded TWSE/TPEx historical monthly OHLCV sample.

NOT a full-universe backtest, adjusted-price series, or trading signal.
Historical stock membership, halt events, official dates, and PIT are not verified.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Representative *research* samples only. No inference about all stock universe.
SAMPLES = (
    ("twse", "2330", "2010-01"),
    ("twse", "2330", "2016-01"),
    ("twse", "2330", "2025-01"),
    ("tpex", "8069", "2010-01"),
    ("tpex", "6488", "2016-01"),
    ("tpex", "6488", "2025-01"),
)
FIELDS = ("date", "stock_id", "market", "open", "high", "low", "close",
          "volume_shares", "turnover_twd")
MAX_ATTEMPTS = 5
TIMEOUT_SECONDS = 20
MAX_BODY_BYTES = 8 * 1024 * 1024
RETRYABLE_HTTP = frozenset((408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524))
ALLOWED_URL = {
    "twse": ("www.twse.com.tw", "/rwd/zh/afterTrading/STOCK_DAY"),
    "tpex": ("www.tpex.org.tw", "/www/zh-tw/afterTrading/tradingStock"),
}


class DownloadError(Exception):
    def __init__(self, category: str, attempts: int, http_code: int | None = None):
        super().__init__(category)
        self.category, self.attempts, self.http_code = category, attempts, http_code


def url_for(market: str, stock_id: str, month: str) -> str:
    if market not in ALLOWED_URL or not re.fullmatch(r"[0-9]{4,6}", stock_id):
        raise ValueError("Unsupported market or invalid stock ID")
    if not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", month):
        raise ValueError("Month must be YYYY-MM, 2000–2099")
    y, m = map(int, month.split("-"))
    if y < 2010 and market == "twse":
        raise ValueError("TWSE per-symbol published data begins 2010-01-04")
    host, path = ALLOWED_URL[market]
    query = ({"date": f"{y:04d}{m:02d}01", "stockNo": stock_id, "response": "json"}
             if market == "twse" else
             {"code": stock_id, "date": f"{y:04d}/{m:02d}/01", "response": "json"})
    return f"https://{host}{path}?" + urllib.parse.urlencode(query)


def _sleep_delay(attempt: int, retry_after: str | None, jitter) -> float:
    seconds = min(30.0, float(2 ** attempt))
    if retry_after:
        try:
            seconds = max(seconds, min(30.0, float(retry_after)))
        except (OverflowError, ValueError):
            pass
    return min(30.0, seconds + max(0.0, min(float(jitter()), .5)))


def fetch(url: str, *, opener=urllib.request.urlopen, sleep=time.sleep,
          jitter=random.random, max_attempts: int = MAX_ATTEMPTS) -> tuple[bytes, int]:
    split = urllib.parse.urlsplit(url)
    if (split.scheme != "https" or (split.hostname, split.path) not in ALLOWED_URL.values()
            or split.username or split.password or not 1 <= max_attempts <= MAX_ATTEMPTS):
        raise ValueError("URL or attempts outside approved research limits")
    request = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "TWVolumeHistoricalResearch/1.0 (bounded sample)",
    })
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(request, timeout=TIMEOUT_SECONDS) as resp:
                raw = resp.read(MAX_BODY_BYTES + 1)
            if len(raw) > MAX_BODY_BYTES:
                raise DownloadError("response_too_large", attempt)
            # HTTP 200 WAF/HTML or transient invalid JSON can be retried.
            try:
                json.loads(raw.decode("utf-8-sig"))
            except (UnicodeError, ValueError):
                if attempt == max_attempts:
                    raise DownloadError("non_json_after_retries", attempt)
                sleep(_sleep_delay(attempt, None, jitter))
                continue
            return raw, attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE_HTTP or attempt == max_attempts:
                raise DownloadError("http_error", attempt, exc.code) from exc
            header = exc.headers.get("Retry-After") if exc.headers else None
            sleep(_sleep_delay(attempt, header, jitter))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise DownloadError("network_retry_exhausted", attempt) from exc
            sleep(_sleep_delay(attempt, None, jitter))
    raise AssertionError("Unreachable")


def iso_date(raw: str) -> str:
    val = str(raw).strip().replace("*", "").replace("＊", "")
    match = re.fullmatch(r"([0-9]{2,4})/([0-9]{1,2})/([0-9]{1,2})", val)
    if not match:
        raise ValueError("Unrecognized ROC/Gregorian trading date")
    year, month, day = map(int, match.groups())
    if year < 1911:
        year += 1911
    return dt.date(year, month, day).isoformat()


def _numeric(value) -> float:
    if not isinstance(value, (str, int, float)):
        raise ValueError("Unexpected numeric type")
    val = str(value).strip().replace(",", "")
    if val in ("", "--", "-", "X", "除權", "除息"):
        raise ValueError("Unavailable numeric price or volume")
    result = float(val)
    if not math.isfinite(result):
        raise ValueError("Nonfinite price or volume")
    return result


def parse_month(raw: bytes, market: str, stock_id: str, month: str) -> dict:
    """Preserve rejected/suspended bars as QA counts; never invent zero-volume bars."""
    payload = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("Unexpected official monthly result type")
    if market == "twse":
        if payload.get("stat") != "OK":
            # A known status is not a valid traded-bars response.
            return {"state": "not_available_unverified", "provider_status": str(payload.get("stat", ""))[:160],
                    "bars": [], "invalid_rows": 0, "source_rows": 0}
        data = payload.get("data")
    elif market == "tpex":
        tables = payload.get("tables")
        if not isinstance(tables, list):
            raise ValueError("TPEx tables absent/invalid")
        if not tables:
            return {"state": "not_available_unverified", "provider_status": "empty_tables",
                    "bars": [], "invalid_rows": 0, "source_rows": 0}
        if not isinstance(tables[0], dict):
            raise ValueError("TPEx first table invalid")
        data = tables[0].get("data")
    else:
        raise ValueError("Unknown market")
    if not isinstance(data, list):
        raise ValueError("Missing monthly rows")
    bars, bad, seen = [], 0, set()
    for row in data:
        if not isinstance(row, list) or len(row) < 7:
            bad += 1
            continue
        try:
            day = iso_date(row[0])
            if not day.startswith(month):
                raise ValueError("Day outside requested month")
            if day in seen:
                raise ValueError("Duplicate trading day")
            volume = _numeric(row[1]) * (1000 if market == "tpex" else 1)
            amount = _numeric(row[2]) * (1000 if market == "tpex" else 1)
            o, h, l, c = [_numeric(row[k]) for k in (3, 4, 5, 6)]
            if min(o, h, l, c) <= 0 or volume <= 0 or amount <= 0 or h < max(o, c, l) or l > min(o, c, h):
                raise ValueError("Invalid traded OHLCV")
            if not volume.is_integer():
                raise ValueError("Share volume not integer")
            seen.add(day)
            bars.append({"date": day, "stock_id": stock_id, "market": market, "open": o,
                         "high": h, "low": l, "close": c, "volume_shares": int(volume),
                         "turnover_twd": round(amount)})
        except (TypeError, ValueError, OverflowError):
            bad += 1
    bars.sort(key=lambda row: row["date"])
    return {"state": "observed" if bars else "not_available_unverified",
            "source_rows": len(data), "invalid_rows": bad, "bars": bars,
            "first_date": bars[0]["date"] if bars else None,
            "last_date": bars[-1]["date"] if bars else None}


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def run(out: Path, *, downloader=fetch, sleep=time.sleep, samples=SAMPLES) -> dict:
    """A bounded sample with file-level checkpoints; no full-universe data pulls."""
    out.mkdir(parents=True, exist_ok=True)
    raw_dir = out / "raw"
    bars_dir = out / "bars"
    raw_dir.mkdir(exist_ok=True)
    bars_dir.mkdir(exist_ok=True)
    entries = []
    for idx, (market, stock, month) in enumerate(samples):
        url = url_for(market, stock, month)
        stem = f"{idx:02d}_{market}_{stock}_{month}"
        raw_path = raw_dir / (stem + ".json")
        csv_path = bars_dir / (stem + ".csv")
        checked_at = dt.datetime.now(dt.timezone.utc).isoformat()
        entry = {"market": market, "stock_id": stock, "month": month,
                 "url": url, "retrieved_at": checked_at}
        try:
            if raw_path.exists():
                # Never trust unverified existing cache files. Reparse and mark source of bytes.
                raw = raw_path.read_bytes()
                json.loads(raw.decode("utf-8-sig"))
                attempts = 0
                entry["cache_status"] = "local_checkpoint_replayed"
            else:
                raw, attempts = downloader(url)
                _atomic_write(raw_path, raw)
                entry["cache_status"] = "new_download"
            entry.update(attempts=attempts, raw_path=str(raw_path.relative_to(out)),
                         raw_sha256=_hash(raw_path), raw_bytes=len(raw))
            parsed = parse_month(raw, market, stock, month)
            entry.update(state=parsed["state"], source_rows=parsed["source_rows"],
                         invalid_rows=parsed["invalid_rows"],
                         first_date=parsed.get("first_date"), last_date=parsed.get("last_date"),
                         provider_status=parsed.get("provider_status"))
            if parsed["bars"]:
                with csv_path.open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.DictWriter(handle, fieldnames=FIELDS)
                    writer.writeheader()
                    writer.writerows(parsed["bars"])
                entry.update(csv_path=str(csv_path.relative_to(out)),
                             csv_sha256=_hash(csv_path), valid_bars=len(parsed["bars"]))
            else:
                entry["valid_bars"] = 0
        except DownloadError as exc:
            entry.update(state="request_failed", attempts=exc.attempts,
                         error_type=exc.category, http_code=exc.http_code)
        except (OSError, ValueError, TypeError, OverflowError) as exc:
            entry.update(state="validation_failed", error_type=type(exc).__name__)
        entries.append(entry)
        manifest = {"schema_version": 1, "scope": "bounded_monthly_official_probe",
                    "download_policy": "no_implicit_market_wide_scaling",
                    "point_in_time_verified": False,
                    "corporate_action_adjusted": False,
                    "historical_universe_verified": False,
                    "samples": entries,
                    "next_stage_started": False}
        _atomic_write(out / "monthly_manifest.json",
                      (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
        if idx + 1 < len(samples):
            sleep(1.5)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("monthly-history-output"))
    args = parser.parse_args()
    report = run(args.out)
    print(json.dumps({"sample_count": len(report["samples"]), "summary": [
        {"market": e["market"], "stock_id": e["stock_id"], "month": e["month"],
         "state": e["state"], "valid_bars": e.get("valid_bars", 0),
         "attempts": e.get("attempts"), "http_code": e.get("http_code")}
        for e in report["samples"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
