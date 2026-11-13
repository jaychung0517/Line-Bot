"""Recover 1,278 REAL official TWSE OGD31612 dividend-decision source rows OFFLINE.

Original 2026-11-12 official source archive #14027021319 has exact SHA and
was previously private-Drive restored byte-identically. Its first pass
correctly refused unknown board-date sentinel "0". Reparse the IDENTICAL
raw original bytes, not a second provider request. Original fiscal-year
distributions are 2025 1118 / 2026 160, NOT all 2006–2026 actions.
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import zipfile

from research_backtest import p0_twse_ogd31612_dividend_decisions as original

SCHEMA="P0_TWSE_OGD31612_VERIFIED_1278_DECISION_ROWS_FROZEN_ORIGINAL_REPLAY_V1"
SOURCE_GITHUB_ARTIFACT=14027021319
FROZEN_SOURCE_ZIP_SHA="460407f9bfebdc3cb9c82819c58320a1d0d4dca5dbc18e67b00b2d96fec66ffd"
FROZEN_ORIGINAL_JSON_SHA="7c36f16118d5a42cadf8fa9e859a3f6d599a0961e8bc724e021c8ae532af0999"
EXPECTED_ROWS=1278
EXPECTED_ORIGINAL_BYTES=2565066
EXPECTED_YEARS={"2025":1118,"2026":160}
EXPECTED_SOURCE_REPORT_DATE="2026-11-12"
EXPECTED_CODES=1116
EXPECTED_BOARD=1277
EXPECTED_SHAREHOLDER=551
EXPECTED_CASH=927
EXPECTED_STOCK=78
FILE="twse_ogd31612_1278_original_dividend_decisions_expost.csv"


def extract_source(original_zip:bytes):
    if original.sha(original_zip)!=FROZEN_SOURCE_ZIP_SHA:
        raise ValueError("Frozen owner-private exact original source ZIP SHA changed")
    with zipfile.ZipFile(io.BytesIO(original_zip)) as z:
        if z.testzip() is not None:
            raise ValueError("Frozen CBC? OGD31612 original ZIP member CRC failed")
        names=set(z.namelist())
        if names!={original.ORIGINAL,"manifest.json","quality_gate.json"}:
            raise ValueError("Source artifact has unexpected member inventory")
        manifest=json.loads(z.read("manifest.json"))
        quality=json.loads(z.read("quality_gate.json"))
        raw=z.read(original.ORIGINAL)
    if any(manifest.get(k)!=v for k,v in {
        "schema":original.SCHEMA,
        "official_source":original.SOURCE,
        "government_dataset":original.PORTAL,
        "source_license":original.LICENSE_NAME,
        "source_license_url":original.LICENSE,
        "max_successful_official_requests":1,
        "original_sha256":FROZEN_ORIGINAL_JSON_SHA,
        "original_bytes":EXPECTED_ORIGINAL_BYTES,
        "source_status":"SOURCE_SCHEMA_OR_CONTENT_UNVERIFIED",
        "all_time_dividend_event_history_complete":False,
        "issuer_code_PIT_known":False,
        "ex_day_cash_and_share_entitlements_verified":False,
    }.items()) or quality.get("status")!="STOP_REVIEW_REQUIRED":
        raise ValueError("Frozen original legal authority/SHA/retrieval/PIT gates drifted")
    if len(raw)!=EXPECTED_ORIGINAL_BYTES or original.sha(raw)!=FROZEN_ORIGINAL_JSON_SHA:
        raise ValueError("Original government licensed raw dividend JSON exact SHA changed")
    return raw,manifest


def outputs(archived_original_zip:bytes):
    raw,prior=extract_source(archived_original_zip)
    rows,stats=original.normalize(raw)
    if (len(rows)!=EXPECTED_ROWS
        or stats["dividend_fiscal_year_counts"]!=EXPECTED_YEARS
        or stats["distinct_source_code_strings"]!=EXPECTED_CODES
        or stats["source_rows_with_reported_board_proposal_day"]!=EXPECTED_BOARD
        or stats["source_rows_with_reported_shareholder_day"]!=EXPECTED_SHAREHOLDER
        or stats["rows_with_any_positive_cash_per_share"]!=EXPECTED_CASH
        or stats["rows_with_any_positive_stock_distribution_per_share"]!=EXPECTED_STOCK
        or {r["source_report_asof_date"] for r in rows}!={EXPECTED_SOURCE_REPORT_DATE}):
        raise ValueError("Actual 1278 original source reports/year/decision rates changed")
    data=original.csv_bytes(rows)
    manifest={
        "schema":SCHEMA,
        "original_GitHub_private_source_artifact_id":SOURCE_GITHUB_ARTIFACT,
        "original_source_archive_SHA256":FROZEN_SOURCE_ZIP_SHA,
        "original_original_OGD31612_JSON_SHA256":FROZEN_ORIGINAL_JSON_SHA,
        "original_source_bytes":len(raw),
        "original_source_acquired_utc":prior["retrieved_at_utc"],
        "original_source_publication_report_date":EXPECTED_SOURCE_REPORT_DATE,
        "source_dataset":original.PORTAL,
        "source_url":original.SOURCE,
        "source_license":original.LICENSE_NAME,
        "source_license_url":original.LICENSE,
        "source_kind":"TWSE listed dividends fiscal-year proposal, not actual ex/pay dates",
        "source_decision_stage_counts_and_years":stats,
        "normalized_derived_record_count":len(rows),
        "normalized_CSV_SHA256":original.sha(data),
        "normalized_CSV_bytes":len(data),
        "source_has_all_2006_2026_dividends":False,
        "source_includes_historically_delisted_and_OTC":False,
        "original_vendor_requests_this_offline_run":0,
        "realized_cash_stock_entitlement_trade_R_known":False,
        "source_report_time_not_historical_PIT_board_decision_timestamp":True,
    }
    gate={
        "status":"STOP_REVIEW_REQUIRED",
        "source_licensed_dividend_proposal_event_rows_exactly_replayed":1278,
        "source_2025_2026_fiscal_year_distribution_verified":True,
        "delisted_OTC_and_full_2006_2026_entitlement_history":"NOT_VERIFIED",
        "actual_ex_dividend_ex_rights_record_and_cash_payment_dates":"NOT_VERIFIED",
        "historical_known_at_for_prior_bar_signal":"NOT_VERIFIED",
        "original_500_prior_bars_and_all_daily_market_data":"NOT_VERIFIED",
        "after_cost_realized_R_portfolio_swing_exit":"NOT_COMPUTED",
    }
    return {FILE:data,"manifest.json":original.canonical(manifest),
            "quality_gate.json":original.canonical(gate)}


def run(src_zip:Path,out:Path,verify:bool):
    files=outputs(src_zip.read_bytes())
    if verify:
        if not out.is_dir() or out.is_symlink():
            raise ValueError("Missing normalized 1278 source rows")
        if {p.name for p in out.iterdir()}!=set(files):
            raise ValueError("Unreviewed derived artifact file inventory changed")
        for name,content in files.items():
            f=out/name
            if f.is_symlink() or f.read_bytes()!=content:
                raise ValueError("Raw original source-derived CSV bytes not reproducible "+name)
    else:
        out.mkdir(parents=True,exist_ok=False)
        for name,content in files.items():
            (out/name).write_bytes(content)
    m=json.loads(files["manifest.json"])
    return {
        "source_observed_decision_rows":m["normalized_derived_record_count"],
        "source_fiscal_years":m["source_decision_stage_counts_and_years"]["dividend_fiscal_year_counts"],
        "source_report_date":m["original_source_publication_report_date"],
        "full_company_action_payment_PIT_verified":False,
        "after_cost_swing_profit_computed":False,
        "independent_replay":verify,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    print(json.dumps(run(args.original_zip,args.out,args.verify),
                     ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
