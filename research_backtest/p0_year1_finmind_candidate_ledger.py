"""Offline P0 candidate-source ledger. Never an issuer/PIT or ordinary-share certification."""
import argparse
import csv
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

SOURCE_ZIPS = {
    "info": "dbd05b027814c7adcfdae8a96be631298bb85f0b508f73b07447b70787b48fe0",
    "other": "7bb132dcf98d67f984b738304d2c3734c84e4eb4a68fa4fafa7e43989409e335",
}
COLUMNS = ("source_market", "source_code", "source_name", "source_industry",
           "source_date_raw", "source_date_usable_for_PIT", "source_kind",
           "ordinary_share_verified", "issuer_identity_verified",
           "candidate_reason", "source_dataset", "source_raw_sha256")
FOUR_DIGIT = re.compile(r"^[0-9]{4}$")
NON_ORDINARY = ("ETF", "ETN", "指數", "債券", "權證", "受益", "存託", "特別股", "REIT")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_source(path, expected, dataset):
    raw_zip = Path(path).read_bytes()
    if sha(raw_zip) != expected:
        raise ValueError("source ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as archive:
        if archive.testzip() is not None:
            raise ValueError("source ZIP CRC mismatch")
        manifest = json.loads(archive.read("manifest.json"))
        matches = [x for x in manifest["dataset_results"]
                   if x["dataset"] == dataset and x["state"] == "SOURCE_VALID"]
        if len(matches) != 1:
            raise ValueError("missing or ambiguous valid source")
        record = matches[0]
        raw = archive.read(record["file"])
        if sha(raw) != record["sha256"]:
            raise ValueError("source member SHA256 mismatch")
        response = json.loads(raw)
        if response.get("status") != 200 or not isinstance(response.get("data"), list):
            raise ValueError("provider response invalid")
        return response["data"], record["sha256"]


def build(info, info_sha, delisted, delisted_sha):
    rows = []
    for item in info:
        market = str(item.get("type") or "")
        code = str(item.get("stock_id") or "")
        name = str(item.get("stock_name") or "")
        industry = str(item.get("industry_category") or "")
        date = item.get("date")
        date_raw = "" if date is None else str(date)
        dated = bool(re.fullmatch(r"\\d{4}-\\d{2}-\\d{2}", date_raw))
        possible = market in ("twse", "tpex") and bool(FOUR_DIGIT.fullmatch(code))
        excluded = any(term.casefold() in (name + " " + industry).casefold()
                       for term in NON_ORDINARY)
        reason = ("NOT_TWSE_TPEX" if market not in ("twse", "tpex")
                  else "NOT_FOUR_DIGIT" if not FOUR_DIGIT.fullmatch(code)
                  else "NON_ORDINARY_LABEL" if excluded
                  else "FOUR_DIGIT_UNVERIFIED_ORDINARY_PIT")
        rows.append((market, code, name, industry, date_raw, str(dated).lower(),
                     "STOCK_INFO_OBSERVATION", "false", "false", reason,
                     "TaiwanStockInfo", info_sha))
    for item in delisted:
        code = str(item.get("stock_id") or "")
        rows.append(("UNKNOWN", code, str(item.get("stock_name") or ""), "",
                     str(item.get("date") or ""), "false",
                     "RETROSPECTIVE_DELISTING_NOT_PIT", "false", "false",
                     "DELISTING_VENUE_ISSUER_ORDINARY_UNVERIFIED",
                     "TaiwanStockDelisting", delisted_sha))
    rows.sort()
    return rows


def run(info_zip, other_zip, outdir):
    info, info_sha = read_source(info_zip, SOURCE_ZIPS["info"], "TaiwanStockInfo")
    delisted, delisted_sha = read_source(other_zip, SOURCE_ZIPS["other"], "TaiwanStockDelisting")
    rows = build(info, info_sha, delisted, delisted_sha)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    table = io.StringIO(newline="")
    writer = csv.writer(table, lineterminator="\\n")
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    csv_bytes = table.getvalue().encode("utf-8")
    (out / "candidate_source_observations.csv").write_bytes(csv_bytes)
    reasons = dict(sorted(Counter(row[9] for row in rows).items()))
    four_digit = sorted({r[1] for r in rows if r[9] == "FOUR_DIGIT_UNVERIFIED_ORDINARY_PIT"})
    manifest = {
        "status": "STOP_REVIEW_REQUIRED",
        "scope": "ALL_SOURCE_ROWS_NOT_ALL_HISTORICAL_ISSUERS",
        "info_source_sha256": info_sha,
        "delisting_source_sha256": delisted_sha,
        "rows": len(rows),
        "reason_counts": reasons,
        "four_digit_unverified_candidate_unique_codes": len(four_digit),
        "candidate_csv_sha256": sha(csv_bytes),
        "historical_issuer_day_denominator": None,
        "ordinary_share_PIT_verified": False,
        "market_month_coverage_percent": None,
        "corporate_actions_verified": False,
        "long_term_private_backup_of_new_output_verified": False,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False,
                                                  sort_keys=True, indent=2) + "\\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--info-zip", required=True)
    parser.add_argument("--other-zip", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.info_zip, args.other_zip, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
