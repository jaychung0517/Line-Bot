"""Offline TWSE lifecycle *candidates* from TWO original licensed artifacts.

No market HTTP requests, no inferred issuer identity, no fake first-trade or
delisting dates. Code matches are source observations, never verified company
intervals. Keep independent name/date/reuse flags and source hashes.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from research_backtest.twse_ogd11542_listings import parse as parse_listings
from research_backtest.twse_ogd11542_gate import evaluate as listing_gate
from research_backtest.twse_delisted_probe import parse_html
from research_backtest.twse_delisted_gate import evaluate as delist_gate

LIST_RUN = 43151110317
DELIST_RUN = 43011367739
LIST_SHA = "59c11d71af978446cdf987be80910d6ec126594944342e3d81189f11a5c23844"
DELIST_SHA = "3ba1395a7549d8ebee35c02350bb5470c9cdde68ddc4339a461b6d19953a9228"
FIELDS = ("code", "newlisting_name", "delisted_name", "source_listing_date",
          "source_delisting_date", "date_relation", "same_exact_company_name",
          "otc_transfer_note_observed", "issuer_identity_verified", "common_share_verified",
          "complete_listing_interval_verified")
TRANSFER = ("code", "company_name", "reported_listing_date", "source_note",
            "otc_to_twse_marked", "transfer_date_verified", "issuer_identity_verified")
FLAGS = ("historical_member_universe_verified", "issuer_identity_verified",
         "common_share_verified", "complete_listing_interval_verified",
         "point_in_time_verified", "full_market_backtest_enabled")


def hashbytes(data):
    return hashlib.sha256(data).hexdigest()


def csv_bytes(rows, fieldnames):
    from io import StringIO
    obj = StringIO(newline="")
    writer = csv.DictWriter(obj, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return obj.getvalue().encode("utf-8")


def compare(list_dir, delist_dir, *, list_sha=LIST_SHA, delist_sha=DELIST_SHA):
    for folder in (list_dir, delist_dir):
        if not folder.is_dir() or folder.is_symlink():
            raise ValueError("Missing/symlinked source artifact directory")
    list_manifest = json.loads((list_dir / "manifest.json").read_text(encoding="utf-8"))
    delist_manifest = json.loads((delist_dir / "manifest.json").read_text(encoding="utf-8"))
    list_q = listing_gate(list_manifest, list_dir)
    delist_q = delist_gate(delist_manifest, delist_dir)
    if (list_q["status"] != "STOP_REVIEW_REQUIRED" or list_q["errors"] or
            delist_q["status"] != "STOP_REVIEW_REQUIRED" or delist_q["errors"]):
        raise ValueError("Prior source-specific quality gate failed")
    listing_file = list_dir / "original.csv"
    delist_file = delist_dir / "raw_twse_delist.html"
    if listing_file.is_symlink() or delist_file.is_symlink():
        raise ValueError("Symlinked source forbidden")
    raw_listing = listing_file.read_bytes()
    raw_delist = delist_file.read_bytes()
    if hashbytes(raw_listing) != list_sha or hashbytes(raw_delist) != delist_sha:
        raise ValueError("Pinned original official source SHA256 mismatch")
    source = parse_listings(raw_listing)
    listing_rows = source.pop("rows")
    delist_rows = parse_html(raw_delist)
    if (source["observations"] != list_manifest.get("observations") or
            len(delist_rows) != delist_manifest.get("observations")):
        raise ValueError("Observed source rows differ from official manifests")
    # Original note text must be read from the ORIGINAL file; normalized
    # listings deliberately omitted notes and may not substitute for it.
    import io
    decoded = raw_listing.decode("utf-8-sig") if source["encoding"] == "utf-8-sig" else raw_listing.decode("cp950")
    rd = csv.DictReader(io.StringIO(decoded, newline=""))
    if "備註" not in (rd.fieldnames or []):
        raise ValueError("Note column missing from official original")
    notes = {}
    for row in rd:
        code = str(row["公司代號"] or "").strip()
        if code in notes:
            raise ValueError("Duplicate code: multiple source listing events unresolved")
        notes[code] = str(row["備註"] or "").strip()
    by_code = {}
    for row in listing_rows:
        code = row["security_code"]
        if code in by_code or code not in notes:
            raise ValueError("Source listing code ambiguous or notes missing")
        by_code[code] = row
    overlaps = []
    for end in delist_rows:
        code = end["stock_id"]
        candidate = by_code.get(code)
        if candidate is None:
            continue
        first, last = candidate["reported_first_trade_date"], end["delisted_date"]
        relation = ("NO_LISTING_DATE" if first is None
                    else "SOURCE_START_AFTER_EXIT" if first > last
                    else "SOURCE_START_NOT_AFTER_EXIT")
        overlaps.append({
            "code": code, "newlisting_name": candidate["company_short_name"],
            "delisted_name": end["company_name"],
            "source_listing_date": first, "source_delisting_date": last,
            "date_relation": relation,
            "same_exact_company_name": candidate["company_short_name"] == end["company_name"],
            "otc_transfer_note_observed": "櫃轉市" in notes[code],
            "issuer_identity_verified": False, "common_share_verified": False,
            "complete_listing_interval_verified": False,
        })
    overlaps.sort(key=lambda r: (r["code"], r["source_delisting_date"]))
    transfers = []
    for code in sorted(by_code):
        note = notes[code]
        if "櫃轉市" not in note:
            continue
        row = by_code[code]
        transfers.append({
            "code": code, "company_name": row["company_short_name"],
            "reported_listing_date": row["reported_first_trade_date"],
            "source_note": note,
            "otc_to_twse_marked": True,
            "transfer_date_verified": False, "issuer_identity_verified": False,
        })
    groups = dict(Counter(x["date_relation"] for x in overlaps))
    return {
        "schema_version": 1,
        "state": "TWO_OFFICIAL_EX_POST_SOURCES_UNVERIFIED_IDENTITY",
        "source_runs": {"twse_11542": LIST_RUN, "twse_11543": DELIST_RUN},
        "source_raw_sha256": {"twse_11542": list_sha, "twse_11543": delist_sha},
        "listings_source_rows": len(listing_rows), "delistings_source_rows": len(delist_rows),
        "matched_code_pairs": len(overlaps),
        "overlap_date_classes": dict(sorted(groups.items())),
        "dated_pair_exact_names": sum(x["source_listing_date"] is not None and
                                       x["same_exact_company_name"] for x in overlaps),
        "dated_pair_name_mismatch": sum(x["source_listing_date"] is not None and
                                        not x["same_exact_company_name"] for x in overlaps),
        "undated_pair_name_mismatch": sum(x["source_listing_date"] is None and
                                          not x["same_exact_company_name"] for x in overlaps),
        "total_otc_transfer_note_leads": len(transfers),
        "otc_transfer_note_leads_with_listing_date": sum(x["reported_listing_date"] is not None
                                                         for x in transfers),
        "otc_transfer_note_leads_without_listing_date": sum(x["reported_listing_date"] is None
                                                            for x in transfers),
        "real_membership_pct": None,
        "source_notes_are_not_verified_transfer_effective_dates": True,
        **{flag: False for flag in FLAGS},
    }, overlaps, transfers


def run(list_dir, delist_dir, output, **pins):
    output.mkdir(parents=True, exist_ok=False)
    try:
        manifest, pairs, transfers = compare(list_dir, delist_dir, **pins)
        for name, rows, fields in (("code_overlap_candidates.csv", pairs, FIELDS),
                                    ("otc_transfer_note_candidates.csv", transfers, TRANSFER)):
            raw = csv_bytes(rows, fields)
            (output / name).write_bytes(raw)
            manifest[name + "_sha256"] = hashbytes(raw)
            manifest[name + "_bytes"] = len(raw)
    except (OSError, ValueError, UnicodeError, TypeError, KeyError, IndexError) as e:
        manifest = {"schema_version": 1, "state": "STOP_ERROR", "error": str(e)[:240],
                    "real_membership_pct": None, **{flag: False for flag in FLAGS}}
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def verify(list_dir, delist_dir, output, **pins):
    errors = []
    try:
        actual = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        expected, pairs, transfers = compare(list_dir, delist_dir, **pins)
        if actual.get("state") != "TWO_OFFICIAL_EX_POST_SOURCES_UNVERIFIED_IDENTITY":
            errors.append("Report state is not safe for lifecycle candidate review")
        for flag in FLAGS:
            if actual.get(flag) is not False:
                errors.append("Unverified company identity/market history flag " + flag)
        for k, value in expected.items():
            if actual.get(k) != value:
                errors.append("Independent original-source mismatch: " + k)
        for name, rows, fields in (("code_overlap_candidates.csv", pairs, FIELDS),
                                    ("otc_transfer_note_candidates.csv", transfers, TRANSFER)):
            path = output / name
            if path.is_symlink() or not path.is_file():
                errors.append("Missing derived source candidates: " + name)
                continue
            body = path.read_bytes()
            if body != csv_bytes(rows, fields) or hashbytes(body) != actual.get(name + "_sha256") or len(body) != actual.get(name + "_bytes"):
                errors.append("Derived candidates not original-source reproducible: " + name)
    except (OSError, ValueError, TypeError, KeyError, IndexError, UnicodeError):
        errors.append("Cannot replay both original licensed sources")
    report = {
        "status": "STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code": 2 if errors else 3, "errors": errors,
        "pending": [
            "Same code and name do NOT independently verify identical issuer across years",
            "A source start date after a past delisting suggests code reuse, relisting or definition conflicts, NOT a valid joined company interval",
            "Source notes containing OTC transfer do NOT prove transfer effective date, source TPEx endpoint or eligibility",
            "Missing listing start is UNKNOWN; never infer 2006-2010 or earlier listing dates",
            "Need independent issuer identifiers, full TPEx delisting/transfers, common-share type, market sessions, PIT and price archive",
        ],
        "historical_universe_verified": False,
        "full_market_backtest_enabled": False, "next_stage_started": False,
    }
    (output / "quality_gate.json").write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--listings", type=Path, required=True)
    a.add_argument("--delistings", type=Path, required=True)
    a.add_argument("--out", type=Path, default=Path("twse-lifecycle-candidates"))
    a.add_argument("--verify", action="store_true")
    args = a.parse_args()
    if args.verify:
        r = verify(args.listings, args.delistings, args.out)
        print(json.dumps(r, ensure_ascii=False))
        raise SystemExit(r["exit_code"])
    m = run(args.listings, args.delistings, args.out)
    print(json.dumps({k: m.get(k) for k in (
        "state", "listings_source_rows", "delistings_source_rows",
        "matched_code_pairs", "overlap_date_classes",
        "dated_pair_exact_names", "dated_pair_name_mismatch",
        "total_otc_transfer_note_leads",
        "otc_transfer_note_leads_with_listing_date",
        "otc_transfer_note_leads_without_listing_date", "error")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
