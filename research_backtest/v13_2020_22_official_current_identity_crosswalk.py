"""Offline official CURRENT issuer-snapshot crosswalk for 247 empty 2020-22 codes.

No provider GETs, no new official source requests, no trading/PnL and no
modification of the existing historical state, production scanner or LINE.
Official current-company listing dates are retrospective LEADS, not a
verified 2020-22 issuer-day point-in-time membership interval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from research_backtest.dual_market_current_identity import load_snapshot
from research_backtest.v13_2020_22_empty_source_pit_triage import (
    REVIEW_BOTH, REVIEW_LATER, triage,
)

REVIEW_COLUMNS = (
    "code", "2020_2022_source_response_state", "2020_2022_source_rows",
    "2023_2026_source_response_state",
    "2023_2026_first_price_date_candidate",
    "2023_2026_price_bars_candidate", "triage",
    "official_listing_date_verified", "historic_ordinary_share_PIT_verified",
    "corporate_rights_verified", "repeat_existing_2020_2022_GET_required",
)
OUTPUT_COLUMNS = (
    "code", "price_window_category", "later_first_price_date",
    "current_snapshot_review_class", "current_twse_name",
    "current_twse_registration_id", "current_twse_listing_date",
    "current_tpex_name", "current_tpex_registration_id",
    "current_tpex_listing_date", "historical_listing_interval_verified",
    "historical_ordinary_share_pit_verified", "requires_official_2020_22_roster",
    "requires_issuer_lifecycle_review",
)
EXPECTED_COUNTS = {"zero_source": 247, "recent_price": 143, "both_empty": 104}
END = date(2022, 12, 31)


def _day(value: str) -> date | None:
    if not value:
        return None
    if not re.fullmatch(r"\\d{4}-\\d{2}-\\d{2}", value):
        raise ValueError("Issuer listing date is not an ISO date")
    return date.fromisoformat(value)


def _source_identity(record: dict | None) -> tuple[str, str, str]:
    if record is None:
        return "", "", ""
    if (record.get("snapshot_only") != "True"
            or record.get("point_in_time_verified") != "False"):
        raise ValueError("A retrospective company snapshot was mislabeled as PIT")
    name = record.get("company_name", "")
    reg = record.get("company_registration_id", "")
    listed = record.get("listed_date_observed", "")
    if not name or (reg and (not re.fullmatch(r"\\d{8}", reg) or reg == "00000000")):
        raise ValueError("Invalid current official issuer identity")
    _day(listed)
    return name, reg, listed


def reconcile(reviews: list[dict], twse: dict, tpex: dict, *,
              expected_counts: dict | None = EXPECTED_COUNTS) -> tuple[dict, list[dict]]:
    codes = [r.get("code") for r in reviews]
    if (codes != sorted(set(codes))
            or any(not isinstance(c, str) or not re.fullmatch(r"\\d{4}", c) for c in codes)):
        raise ValueError("Input 2020-22 review census has missing/duplicate/invalid codes")
    categories = Counter(r.get("triage") for r in reviews)
    if expected_counts is not None and (
        len(reviews) != expected_counts["zero_source"]
        or categories[REVIEW_LATER] != expected_counts["recent_price"]
        or categories[REVIEW_BOTH] != expected_counts["both_empty"]
        or len(categories) != 2
    ):
        raise ValueError("Owner-private 247 / 143 / 104 source census changed")
    answers = []
    classes = Counter()
    for entry in reviews:
        if (set(entry) != set(REVIEW_COLUMNS)
                or entry["2020_2022_source_response_state"] != "SOURCE_REVIEW_REQUIRED"
                or entry["2020_2022_source_rows"] != 0
                or entry["official_listing_date_verified"] is not False
                or entry["historic_ordinary_share_PIT_verified"] is not False
                or entry["corporate_rights_verified"] is not False
                or entry["repeat_existing_2020_2022_GET_required"] is not False):
            raise ValueError("Input review contradicts immutable zero-source/PIT evidence")
        code = entry["code"]
        later_date = entry["2023_2026_first_price_date_candidate"]
        _day(later_date)
        if (entry["triage"] == REVIEW_LATER and
                (not later_date or not "2023-01-01" <= later_date <= "2026-11-13")):
            raise ValueError("Invalid later observed price evidence")
        if entry["triage"] == REVIEW_BOTH and later_date:
            raise ValueError("Both-empty record unexpectedly contains later prices")
        l = twse.get(code)
        r = tpex.get(code)
        ln, lr, ld = _source_identity(l)
        rn, rr, rd = _source_identity(r)
        dates = [_day(x) for x in (ld, rd) if x]
        lifecycle = False
        if l and r:
            cls = "TWO_CURRENT_MARKETS_SAME_CODE_NEEDS_ISSUER_IDENTITY_REVIEW"
            lifecycle = True
        elif not (l or r):
            cls = "ABSENT_FROM_CURRENT_SNAPSHOTS_NEEDS_HISTORIC_DELIST_TRANSFER_SOURCE"
            lifecycle = True
        elif not dates:
            cls = "CURRENT_SNAPSHOT_LISTING_DATE_MISSING"
            lifecycle = True
        elif later_date and _day(later_date) < dates[0]:
            # OTC-to-TWSE transfer, code reuse, renamed issuer or source mismatch:
            # current-market initial listing date is not necessarily first ever trade.
            cls = "LATER_PRICE_PREDATES_CURRENT_MARKET_LISTING_REVIEW"
            lifecycle = True
        elif dates[0] > END:
            cls = "POST_2022_CURRENT_MARKET_LISTING_DATE_LEAD_ONLY"
            lifecycle = True
        else:
            cls = "BY_2022_CURRENT_MARKET_LISTING_DATE_LEAD_PRICE_GAP_REVIEW"
        classes[cls] += 1
        answers.append({
            "code": code,
            "price_window_category": entry["triage"],
            "later_first_price_date": later_date,
            "current_snapshot_review_class": cls,
            "current_twse_name": ln,
            "current_twse_registration_id": lr,
            "current_twse_listing_date": ld,
            "current_tpex_name": rn,
            "current_tpex_registration_id": rr,
            "current_tpex_listing_date": rd,
            "historical_listing_interval_verified": False,
            "historical_ordinary_share_pit_verified": False,
            "requires_official_2020_22_roster": True,
            "requires_issuer_lifecycle_review": lifecycle,
        })
    return ({
        "schema": "V13_2020_22_ZERO_SOURCE_CURRENT_OFFICIAL_IDENTITY_CROSSWALK_V1",
        "source_review_codes": len(reviews),
        "recent_price_codes": categories[REVIEW_LATER],
        "both_empty_codes": categories[REVIEW_BOTH],
        "current_snapshot_lead_classes": dict(sorted(classes.items())),
        "official_historic_2020_22_issuer_day_verified": False,
        "historical_security_type_verified": False,
        "delisted_and_transferred_issuer_coverage_verified": False,
        "company_actions_verified": False,
        "formal_market_strategy_enabled": False,
        "performance_recomputed": False,
        "quality_gate": "STOP_REVIEW_REQUIRED",
        "next": "Join dated official TWSE/TPEx 2020-22 issuer-day and listing/termination/transfer evidence, with issue/publication timestamps and instrument type, before any PIT acceptance.",
    }, answers)


def run(old_zip: Path, newer_zip: Path, twse_dir: Path, tpex_dir: Path,
        out: Path) -> dict:
    if out.exists():
        raise FileExistsError("Never overwrite an existing private QA output")
    # Both original state ZIPs have full Drive manifest / raw state SHA replay.
    source_report, reviews = triage(old_zip, newer_zip)
    twse, twse_meta = load_snapshot(twse_dir, "TWSE")
    tpex, tpex_meta = load_snapshot(tpex_dir, "TPEX")
    report, rows = reconcile(reviews, twse, tpex)
    report["owner_private_state_sha256"] = {
        "2020_2022": source_report["2020_2022_state_json_sha256"],
        "2023_2026": source_report["2023_2026_state_json_sha256"],
    }
    report["current_official_source_manifests"] = {
        "TWSE": twse_meta, "TPEX": tpex_meta,
    }
    report["input_source_review_count"] = source_report["2020_2022_zero_source_row_codes"]
    out.mkdir(parents=True, exist_ok=False)
    csvpath = out / "2020_22_247_current_official_identity_review_PRIVATE.csv"
    with csvpath.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    payload = csvpath.read_bytes()
    report["private_csv_sha256"] = sha256(payload).hexdigest()
    report["private_csv_bytes"] = len(payload)
    (out / "official_current_identity_review_summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\\n",
        encoding="utf-8",
    )
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--2020-22-state", type=Path, required=True)
    p.add_argument("--2023-26-state", type=Path, required=True)
    p.add_argument("--twse", type=Path, required=True,
                   help="Pre-existing SHA-gated licensed current TWSE issuer artifact directory")
    p.add_argument("--tpex", type=Path, required=True,
                   help="Pre-existing SHA-gated licensed current TPEx issuer artifact directory")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    report = run(getattr(args, "2020_22_state"), getattr(args, "2023_26_state"),
                 args.twse, args.tpex, args.out)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
