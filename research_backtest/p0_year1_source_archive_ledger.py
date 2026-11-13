"""Offline, multi-archive YEAR1 official-source ledger (never strategy results).

Reads owner-private, already-licensed TWSE #11549 / TPEx #11370 OGD-v1
latest-day snapshot ZIPs from prior approved acquisition jobs. The operator
supplies the local ZIP paths; this module DOES NOT fetch provider URLs.

Admission verifies CRC, source+derived SHA, source date, raw schema, status
counts and identities. Repeated (market, day, raw SHA) is idempotent; conflicting
raw revisions are retained as explicit UNKNOWN pending adjudication. Market-day
counts do not establish ordinary-share issuer-day coverage or historical rights.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path, PurePosixPath
import re
import zipfile

YEAR1_START = dt.date(2025, 11, 13)
YEAR1_END = dt.date(2026, 11, 13)
SOURCE_SCHEMA = "P0_OGD_TWSE_TPEX_LATEST_SNAPSHOT_SOURCE_INVENTORY_V1"
DERIVED_SCHEMA = "P0_OGD_DAILY_BARS_RAW_PARTITIONED_SOURCE_ASOF_V1"
LICENSE = "政府資料開放授權條款－第1版 (OGD 1.0)"
LICENSE_URL = "https://data.gov.tw/license"
MAX_MEMBERS = 24
MAX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024
MIN_ROWS = 100
SOURCES = {
    "TWSE": {
        "id": "TWSE", "government_dataset_id": "11549",
        "file": "licensed_open_snapshot_twse.json",
        "url": "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL",
        "fields": ("Date", "Code", "Name", "OpeningPrice", "HighestPrice", "LowestPrice",
                   "ClosingPrice", "TradeVolume", "TradeValue"),
    },
    "TPEX": {
        "id": "TPEX", "government_dataset_id": "11370",
        "file": "licensed_open_snapshot_tpex.json",
        "url": "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes",
        "fields": ("Date", "SecuritiesCompanyCode", "CompanyName", "Open", "High",
                   "Low", "Close", "TradingShares", "TransactionAmount"),
    },
}
CSV_COLUMNS = (
    "market", "source_trade_date", "raw_sha256", "government_dataset_id", "source_url",
    "source_original_rows", "source_priced_rows", "source_unpriced_rows",
    "observed_ordinary_issuer_days", "historical_ordinary_universe_pit",
    "archive_occurrences", "derived_sha_verified", "source_file_revisions",
)
MONTH_COLUMNS = (
    "month", "market", "verified_unique_source_days", "verified_all_security_rows",
    "verified_all_security_priced_rows", "verified_unpriced_rows", "ambiguous_revision_days",
    "expected_official_sessions", "expected_historical_ordinary_issuer_days",
    "percentage_of_year1_ordinary_universe", "ordinary_shares_pit_verified",
    "historical_delisted_included", "warmup_500bar_verified", "corporate_actions_verified",
    "year1_admitted",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def numeric(value, *, integer=False):
    text = str(value).replace(",", "").strip()
    if text in ("", "-", "--", "---", "----", "X", "N/A", "nan", "None", "null"):
        return None
    try:
        v = Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid source numeric") from exc
    if not v.is_finite() or v < 0 or (integer and v != v.to_integral_value()):
        raise ValueError("Invalid source numeric value")
    return v


def iso_day(value):
    text = str(value).strip()
    if re.fullmatch(r"\d{7}", text):
        text = f"{int(text[:3]) + 1911:04d}-{text[3:5]}-{text[5:]}"
    elif re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}", text):
        text = "/".join(text.split("/"))
        y, m, d = map(int, text.split("/"))
        text = f"{y:04d}-{m:02d}-{d:02d}"
    elif re.fullmatch(r"\d{3}/\d{1,2}/\d{1,2}", text):
        y, m, d = map(int, text.split("/"))
        text = f"{y+1911:04d}-{m:02d}-{d:02d}"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise ValueError("Unrecognized source date")
    return dt.date.fromisoformat(text)


def verify_original(raw: bytes, venue: dict, entry: dict) -> dict:
    rows = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(rows, list) or len(rows) < MIN_ROWS or len(rows) > 20000:
        raise ValueError("Not a plausible full-venue day source")
    fields = venue["fields"]
    keys = set()
    valid = 0
    dates = set()
    for row in rows:
        if not isinstance(row, dict) or not all(f in row for f in fields):
            raise ValueError("Source schema drift")
        d = iso_day(row[fields[0]])
        dates.add(d)
        code = str(row[fields[1]]).strip()
        if not code or not str(row[fields[2]]).strip() or len(code) > 15:
            raise ValueError("Unusable security code/name")
        if code in keys:
            raise ValueError("Duplicate code on same source day")
        keys.add(code)
        try:
            o, h, l, c = (numeric(row[f]) for f in fields[3:7])
            v = numeric(row[fields[7]], integer=True)
            amount = numeric(row[fields[8]])
            if all(p is not None and p > 0 for p in (o, h, l, c)) and v is not None and v > 0 and amount is not None:
                if not (h >= max(o, c, l) and l <= min(o, c, h)):
                    raise ValueError("Inconsistent priced-row OHLC")
                valid += 1
        except (ValueError, TypeError):
            # Mirrors upstream full-snapshot source parser's conservative
            # interpretation of non-priced/quality exception rows.
            continue
    if len(dates) != 1:
        raise ValueError("Mixed source days")
    day = next(iter(dates))
    summary = entry["summary"]
    if (summary.get("source_date") != day.isoformat() or
        summary.get("all_security_rows") != len(rows) or
        summary.get("unique_source_day_instrument_keys") != len(rows) or
        summary.get("valid_positive_original_price_and_share_rows") != valid or
        summary.get("nonpriced_or_no_trade_source_rows") != len(rows)-valid):
        raise ValueError("Source manifest not reproducible from original bytes")
    return {"day": day, "rows": len(rows), "priced": valid}


def check_zip(path: Path) -> list[dict]:
    payload = path.read_bytes()
    whole_sha = sha256(payload)
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        entries = z.infolist()
        names = [e.filename for e in entries]
        if (len(entries) > MAX_MEMBERS or len(set(names)) != len(names) or
            sum(e.file_size for e in entries) > MAX_UNCOMPRESSED_BYTES):
            raise ValueError("Archive size/member/duplicate limit")
        for item in entries:
            parts = PurePosixPath(item.filename).parts
            if item.filename.startswith("/") or ".." in parts or "\\" in item.filename:
                raise ValueError("Unsafe archive member name")
        if z.testzip() is not None:
            raise ValueError("Source ZIP CRC failed")
        manraw = z.read("manifest.json")
        manifest = json.loads(manraw)
        gate = json.loads(z.read("quality_gate.json"))
        if (manifest.get("schema") != SOURCE_SCHEMA or
            manifest.get("dataset_specific_license") != LICENSE or
            manifest.get("license_url") != LICENSE_URL or
            gate.get("status") != "STOP_REVIEW_REQUIRED" or
            not manifest.get("no_recurring_backfill_or_bulk_provider_crawl") or
            not manifest.get("full_time_series_and_PIT_not_proven")):
            raise ValueError("Unapproved source identity/license/QA gate")
        original_entries = manifest.get("sources")
        if not isinstance(original_entries, list) or len(original_entries) != len(SOURCES):
            raise ValueError("Missing or unexpected market source entries")
        seen_venues = set()
        normalized = json.loads(z.read("normalized/manifest.json")) if "normalized/manifest.json" in names else None
        if normalized:
            if (normalized.get("schema") != DERIVED_SCHEMA or
                normalized.get("source_original_manifest_sha256") != sha256(manraw) or
                normalized.get("source_original_quality_gate_sha256") != sha256(z.read("quality_gate.json"))):
                raise ValueError("Derived-to-original integrity mismatch")
        verified = []
        observed_source_count = 0
        for entry in original_entries:
            market = entry.get("id")
            if market not in SOURCES or market in seen_venues:
                raise ValueError("Invalid or duplicate venue")
            seen_venues.add(market)
            spec = SOURCES[market]
            if any(entry.get(k) != spec[k] for k in ("id", "government_dataset_id", "file", "url")):
                raise ValueError("Provider or OGD dataset swapped")
            if entry.get("state") != "OBSERVED_VALID_SOURCE_SNAPSHOT":
                if spec["file"] in names:
                    raise ValueError("Failed provider cannot have valid original data")
                continue
            raw = z.read(spec["file"])
            if entry.get("bytes") != len(raw) or entry.get("sha256") != sha256(raw):
                raise ValueError("Raw source bytes/SHA changed")
            stats = verify_original(raw, spec, entry)
            observed_source_count += 1
            day = stats["day"]
            if not YEAR1_START <= day <= YEAR1_END:
                # Historical outside-window source is not an error, but it must
                # not be counted toward YEAR1 date coverage.
                continue
            derived_sha = None
            if normalized:
                dlist = [x for x in normalized.get("sources", []) if x.get("market") == market]
                if len(dlist) != 1:
                    raise ValueError("No unique normalized source for venue")
                derived = dlist[0]
                if (derived.get("original_source_sha256") != sha256(raw) or
                    derived.get("source_trade_date") != day.isoformat() or
                    derived.get("source_record_count") != stats["rows"] or
                    derived.get("status_counts", {}).get("PRICED_VALID") != stats["priced"]):
                    raise ValueError("Normalized source manifest mismatch")
                rel = derived.get("derived_csv_path", "")
                expect_prefix = f"date={day.isoformat()}/market={market}/source_sha256={sha256(raw)[:16]}/"
                if not rel.startswith(expect_prefix) or not rel.endswith("/daily_bars_raw.csv"):
                    raise ValueError("Unexpected derived CSV partition path")
                blob = z.read("normalized/" + rel)
                if len(blob) != derived.get("derived_csv_bytes") or sha256(blob) != derived.get("derived_csv_sha256"):
                    raise ValueError("Normalized CSV bytes/SHA mismatch")
                table = list(csv.DictReader(io.StringIO(blob.decode("utf-8-sig"))))
                if len(table) != stats["rows"] or any(
                    x.get("original_source_sha256") != sha256(raw) or
                    x.get("market") != market or x.get("trade_date") != day.isoformat() or
                    x.get("instrument_type_pit") != "NOT_VERIFIED" for x in table
                ):
                    raise ValueError("Derived row attribution/PIT status mismatch")
                derived_sha = sha256(blob)
            verified.append({
                "market":market,
                "source_trade_date":day.isoformat(),
                "raw_sha256":sha256(raw),
                "government_dataset_id":spec["government_dataset_id"],
                "source_url":spec["url"],
                "source_original_rows":stats["rows"],
                "source_priced_rows":stats["priced"],
                "source_unpriced_rows":stats["rows"]-stats["priced"],
                "source_zip_sha256":whole_sha,
                "derived_csv_sha256":derived_sha,
                "source_file_name":path.name,
                "source_collected_at_utc":entry.get("retrieved_at_utc", "UNKNOWN"),
            })
        if seen_venues != set(SOURCES):
            raise ValueError("Both venues' original status records required")
        if normalized and len(normalized.get("sources", [])) != observed_source_count:
            raise ValueError("Extra normalized sources")
    return verified


def _months():
    month = dt.date(YEAR1_START.year, YEAR1_START.month, 1)
    while month <= YEAR1_END:
        yield month.isoformat()[:7]
        month = dt.date(month.year + (month.month == 12), month.month % 12 + 1, 1)


def audit(paths: list[Path]) -> tuple[dict, list[dict], list[dict]]:
    if not paths or len(paths) > 100:
        raise ValueError("Require 1-100 offline source ZIP files")
    distinct = {}
    archives = []
    for path in paths:
        checked = check_zip(path)
        archives.append({"name":path.name, "sha256":sha256(path.read_bytes()),
                         "verified_year1_venue_days":len(checked)})
        for row in checked:
            key = (row["market"], row["source_trade_date"], row["raw_sha256"])
            if key in distinct:
                distinct[key]["archive_occurrences"] += 1
                distinct[key]["source_file_revisions"].append(row["source_zip_sha256"])
                if row["source_original_rows"] != distinct[key]["source_original_rows"]:
                    raise ValueError("Identical raw SHA with different source row count")
                if row["derived_csv_sha256"]:
                    distinct[key]["derived_sha_verified"] = True
            else:
                distinct[key] = dict(row)
                distinct[key]["archive_occurrences"] = 1
                distinct[key]["source_file_revisions"] = [row["source_zip_sha256"]]
                distinct[key]["derived_sha_verified"] = bool(row["derived_csv_sha256"])
    revisions_by_market_day = defaultdict(list)
    for row in distinct.values():
        revisions_by_market_day[(row["market"],row["source_trade_date"])].append(row)
    ambiguous = {key for key, vals in revisions_by_market_day.items() if len(vals) > 1}
    accepted = [vals[0] for key, vals in revisions_by_market_day.items() if key not in ambiguous]
    accepted.sort(key=lambda x:(x["source_trade_date"],x["market"]))
    month_table = []
    for month in _months():
        for market in SOURCES:
            subset = [x for x in accepted if x["market"] == market and x["source_trade_date"].startswith(month)]
            disputed = [key for key in ambiguous if key[0] == market and key[1].startswith(month)]
            month_table.append({
                "month":month, "market":market,
                "verified_unique_source_days":len(subset),
                "verified_all_security_rows":sum(x["source_original_rows"] for x in subset),
                "verified_all_security_priced_rows":sum(x["source_priced_rows"] for x in subset),
                "verified_unpriced_rows":sum(x["source_unpriced_rows"] for x in subset),
                "ambiguous_revision_days":len(disputed),
                "expected_official_sessions":"UNKNOWN",
                "expected_historical_ordinary_issuer_days":"UNKNOWN",
                "percentage_of_year1_ordinary_universe":"UNKNOWN",
                "ordinary_shares_pit_verified":"NOT_VERIFIED",
                "historical_delisted_included":"NOT_VERIFIED",
                "warmup_500bar_verified":"NOT_VERIFIED",
                "corporate_actions_verified":"NOT_VERIFIED",
                "year1_admitted":"NO",
            })
    distinct_rows = []
    for row in sorted(distinct.values(), key=lambda x:(x["source_trade_date"],x["market"],x["raw_sha256"])):
        distinct_rows.append({
            "market":row["market"], "source_trade_date":row["source_trade_date"],
            "raw_sha256":row["raw_sha256"], "government_dataset_id":row["government_dataset_id"],
            "source_url":row["source_url"], "source_original_rows":row["source_original_rows"],
            "source_priced_rows":row["source_priced_rows"], "source_unpriced_rows":row["source_unpriced_rows"],
            "observed_ordinary_issuer_days":"UNKNOWN", "historical_ordinary_universe_pit":"NOT_VERIFIED",
            "archive_occurrences":row["archive_occurrences"],
            "derived_sha_verified":str(row["derived_sha_verified"]).lower(),
            "source_file_revisions":";".join(sorted(set(row["source_file_revisions"]))),
        })
    report = {
        "schema":"YEAR1_MULTI_OFFICIAL_OGD_SOURCE_ARCHIVE_LEDGER_V1",
        "research_window_start":YEAR1_START.isoformat(),
        "research_window_end":YEAR1_END.isoformat(),
        "source_approval_scope":"TWSE OGD #11549 + TPEx OGD #11370 latest-day sources ONLY",
        "archive_count":len(paths),
        "archives":archives,
        "unique_verified_market_source_days":len(accepted),
        "ambiguous_market_days":len(ambiguous),
        "deduplicated_source_versions":len(distinct_rows),
        "verified_all_security_source_rows":sum(x["source_original_rows"] for x in accepted),
        "verified_all_security_priced_rows":sum(x["source_priced_rows"] for x in accepted),
        "verified_unpriced_rows":sum(x["source_unpriced_rows"] for x in accepted),
        "year1_historical_issuer_day_denominator":"UNKNOWN",
        "historical_full_year_market_coverage":"NOT_VERIFIED",
        "warmup_500bar":"NOT_VERIFIED",
        "corporate_actions":"NOT_VERIFIED",
        "historical_dated_bulk_market_source_license":"NOT_VERIFIED",
        "full_market_backtest_enabled":False,
        "quality_gate":"STOP_REVIEW_REQUIRED",
        "no_market_provider_http":True,
        "strategy_analysis":"NOT_PERFORMED",
        "no_new_vendor_history_acquired":True,
    }
    return report, month_table, distinct_rows


def csv_bytes(rows, columns):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def run(paths: list[Path], out: Path):
    report, monthly, sources = audit(paths)
    if out.exists():
        raise FileExistsError("Source ledger destination already exists; preserve previous run")
    out.mkdir(parents=True)
    products = {
        "year1_source_ledger.json": (json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode("utf-8"),
        "year1_market_month_coverage.csv": csv_bytes(monthly,MONTH_COLUMNS),
        "year1_verified_source_days.csv": csv_bytes(sources,CSV_COLUMNS),
    }
    for name,data in products.items():
        (out/name).write_bytes(data)
    index = {name:{"sha256":sha256(data),"bytes":len(data)} for name,data in products.items()}
    (out/"output_manifest.json").write_text(json.dumps(index,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archives",required=True,nargs="+",type=Path)
    p.add_argument("--out",required=True,type=Path)
    args = p.parse_args()
    print(json.dumps(run(args.archives,args.out),ensure_ascii=False,sort_keys=True))


if __name__ == "__main__":
    main()