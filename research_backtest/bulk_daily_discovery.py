"""Read-only discovery of dated *market-wide* official TWSE/TPEx price tables.

This is deliberately bounded to six historical market-days. It does not
construct a historical ordinary-share universe or run trading research.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import time
import urllib.parse
from pathlib import Path

from research_backtest.official_market_probe import SourceRequestError, download_json

SAMPLES = (
    ("twse", "2010-01-04", "2330"),
    ("twse", "2016-01-04", "2330"),
    ("twse", "2025-01-02", "2330"),
    ("tpex", "2010-01-04", "8069"),
    ("tpex", "2016-01-04", "6488"),
    ("tpex", "2025-01-02", "6488"),
)
ROOTS = {
    "twse": "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX",
    "tpex": "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes",
}
REQUIRED = {
    "twse": {"證券代號", "開盤價", "最高價", "最低價", "收盤價"},
    "tpex": {"代號", "開盤", "最高", "最低", "收盤"},
}


def url_for(market: str, day: str) -> str:
    if market not in ROOTS:
        raise ValueError("Unapproved market")
    parsed = dt.date.fromisoformat(day)
    if parsed.isoformat() != day or parsed.year < 2007 or parsed > dt.date(2026, 11, 6):
        raise ValueError("Historical day outside research bounds")
    if market == "twse":
        qs = {"date": day.replace("-", ""), "type": "ALLBUT0999", "response": "json"}
    else:
        qs = {"date": day.replace("-", "/"), "response": "json"}
    return ROOTS[market] + "?" + urllib.parse.urlencode(qs)


def _label(field) -> str:
    return str(field).strip().replace(" ", "").replace("\u3000", "")


def summarize(raw: bytes, market: str, target: str) -> dict:
    payload = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("Market-wide response not a JSON object")
    if payload.get("stat") not in (None, "OK", "ok", "OK!"):
        return {"state": "not_available_unverified", "provider_status": str(payload["stat"])[:120]}
    tables = payload.get("tables")
    if not isinstance(tables, list):
        raise ValueError("Market-wide tables list missing")
    candidates = []
    for index, table in enumerate(tables):
        if not isinstance(table, dict):
            continue
        fields, rows = table.get("fields"), table.get("data")
        if not isinstance(fields, list) or not isinstance(rows, list):
            continue
        normalized = [_label(f) for f in fields]
        if not REQUIRED[market].issubset(set(normalized)):
            continue
        # The official TPEx response has BOTH "上櫃股票行情" and "管理股票".
        # They have the same OHLC schema but are different regulatory categories.
        # Never silently collapse them or call the primary table ordinary shares.
        if any(not isinstance(row, list) or len(row) != len(fields) for row in rows[:10]):
            raise ValueError("Price table row/field count mismatch")
        code_index = normalized.index("證券代號" if market == "twse" else "代號")
        names = [str(row[code_index]).strip() for row in rows
                 if isinstance(row, list) and len(row) > code_index]
        candidates.append({
            "table_index": index, "table_title": _label(table.get("title", "")),
            "rows": len(rows), "field_names": normalized,
            "target_present": target in names,
            "four_digit_codes": sum(bool(re.fullmatch(r"[1-9][0-9]{3}", code))
                                    for code in names),
        })
    if market == "tpex":
        primary = [c for c in candidates if c["table_title"] == "上櫃股票行情"]
        managed = [c for c in candidates if c["table_title"] == "管理股票"]
        unknown = [c for c in candidates if c["table_title"] not in
                   ("上櫃股票行情", "管理股票")]
        if len(primary) != 1 or len(managed) > 1 or unknown:
            return {"state": "schema_unconfirmed", "candidate_tables": len(candidates),
                    "all_table_count": len(tables),
                    "candidate_titles": [c["table_title"] for c in candidates]}
        return {"state": "observed", "all_table_count": len(tables),
                "candidate_tables": len(candidates),
                "price_table": primary[0],
                "separate_regulatory_categories": [
                    {"title": c["table_title"], "rows": c["rows"],
                     "four_digit_codes": c["four_digit_codes"]}
                    for c in managed],
                "security_type_confirmed": False}
    if len(candidates) != 1:
        return {"state": "schema_unconfirmed", "candidate_tables": len(candidates),
                "all_table_count": len(tables)}
    return {"state": "observed", "all_table_count": len(tables),
            "price_table": candidates[0], "security_type_confirmed": False}


def run(out: Path, *, downloader=download_json, sleep=time.sleep, samples=SAMPLES) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    original = out / "raw"
    original.mkdir(exist_ok=True)
    results = []
    for index, (market, day, target) in enumerate(samples):
        url = url_for(market, day)
        entry = {"market": market, "day": day, "target": target, "url": url,
                 "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        try:
            raw, attempts = downloader(url)
            name = f"{index:02d}_{market}_{day}.json"
            (original / name).write_bytes(raw)
            entry.update({"file": f"raw/{name}", "sha256": hashlib.sha256(raw).hexdigest(),
                          "bytes": len(raw), "attempts": attempts})
            entry.update(summarize(raw, market, target))
        except SourceRequestError as exc:
            entry.update({"state": "request_failed", "attempts": exc.attempts,
                          "error_type": exc.category, "http_status": exc.http_status})
        except (ValueError, TypeError, UnicodeError) as exc:
            entry.update({"state": "schema_failed", "error_type": type(exc).__name__})
        results.append(entry)
        manifest = {"schema_version": 1, "scope": "bounded_daily_bulk_schema_discovery",
                    "sources": results, "stock_type_verified": False,
                    "historical_membership_verified": False,
                    "point_in_time_verified": False,
                    "full_market_backtest_enabled": False}
        (out / "bulk_daily_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        if index + 1 < len(samples):
            sleep(1.5)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("bulk-day-output"))
    args = parser.parse_args()
    result = run(args.out)
    print(json.dumps({"samples": [
        {k: record.get(k) for k in ("market", "day", "state", "attempts",
                                    "error_type", "all_table_count", "price_table")}
        for record in result["sources"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
