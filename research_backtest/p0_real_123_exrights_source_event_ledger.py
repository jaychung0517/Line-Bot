"""P0 OFFLINE: real owner-private frozen OGD exrights event source -> dated ledger.

Actual source is original private Artifact #14028775203 (run #43408016900),
from one licensed GET each of TWSE OGD #89748, TPEx #11633, #11634.
No new provider HTTP. Original SHA / source row count / source licence / dated
event values are immutable; preview and next-day reference prices are NOT
confirmed historical known-at-time, paid cash, issuer-PIT or R trade PnL.
"""
from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal,InvalidOperation
import csv
import io
import json
from pathlib import Path
import zipfile

from research_backtest import p0_exrights_ogd_three_source_snapshots as original

SCHEMA="P0_FROZEN_REAL_123_TWSE_TPEX_EXRIGHTS_SOURCE_EVENT_LEDGER_V1"
SOURCE_ARTIFACT_ID=14028775203
PINNED_ORIGINAL_ZIP_SHA="a7de854951eab30df01e87cefab4258b3610b77feced83e3dcd4deb31ed5bc79"
SOURCE_COUNT={"89748":52,"11633":10,"11634":61}
SOURCE_DATE_FIELD={
    "89748":"Date",
    "11633":"Date",
    "11634":"ExRrightsExDividendDate",
}
SOURCE_CODE_FIELD={
    "89748":"Code",
    "11633":"SecuritiesCompanyCode",
    "11634":"SecuritiesCompanyCode",
}
SOURCE_NAME_FIELD={
    "89748":"Name",
    "11633":"CompanyName",
    "11634":"CompanyName",
}
SOURCE_EVENT_TYPE_FIELD={
    "89748":"Exdividend",
    "11633":"ExRightsDiviend",
    "11634":"ExRrightsExDividend",
}
SOURCE_RATIO_FIELD={
    "89748":"StockDividendRatio",
    "11633":None,
    "11634":"StockDividendRatio",
}
SOURCE_STOCK_PER_THOUSAND_FIELD={"89748":None,"11633":"StockDivdendThousandShares","11634":None}
SOURCE_SUBSCRIPTION_FIELD={
    "89748":"SubscriptionRatio",
    "11633":"CashCapitalIncreaseShares",
    "11634":"SubscriptionRatioToNewSharesIssued",
}
SOURCE_REFERENCE_FIELD={
    "89748":None,
    "11633":"ExRightsDiviendQuote",
    "11634":None,
}
FILENAME="twse_tpex_exrights_123_original_source_dated_events.csv"
EXPECTED_PENDING_CASH={"89748":0,"11633":0,"11634":41}
PENDING_CASH_SENTINELS=frozenset(("尚未公告",))
COLUMNS=(
    "original_ogd_dataset_id","market","source_event_kind",
    "source_original_row_number","source_event_date","source_security_code",
    "source_security_name","source_ex_right_or_dividend_category",
    "source_cash_dividend_raw","source_cash_dividend_source_state",
    "source_stock_distribution_ratio_raw",
    "source_stock_dividend_per_thousand_raw",
    "source_subscription_quantity_or_ratio_raw",
    "source_ex_rights_reference_price_raw",
    "source_original_row_json","source_original_SHA256",
    "source_collected_at_utc",
    "original_historic_decision_public_known_at_verified",
    "original_stable_PIT_issuer_ordinary_share_verified",
    "original_entitlement_record_and_payment_verified",
    "source_reference_vs_actual_economic_cashflow_verified",
)
EXPECTED_MIN_MAX={
    "89748":("2026-11-13","2026-12-30"),
    "11633":("2026-11-16","2026-11-16"),
    "11634":("2026-11-04","2027-01-05"),
}


def decimal_source_string(val):
    s=str(val if val is not None else "").strip().replace(",","")
    if s in ("","-","--") or s in PENDING_CASH_SENTINELS:
        # Never turn '尚未公告' into 0. Retain an explicit state and the exact
        # source original JSON per row; numeric cell stays NULL/blank.
        return ""
    try:
        d=Decimal(s)
    except (InvalidOperation,ValueError) as e:
        raise ValueError("Official ex-rights raw Decimal invalid") from e
    if not d.is_finite():
        raise ValueError("Original ex-rights numeric infinity/NaN invalid")
    return format(d,"f")


def cash_source_state(value):
    s=str(value if value is not None else "").strip()
    if s in PENDING_CASH_SENTINELS:
        return "PENDING_SOURCE_ANNOUNCEMENT"
    if s in ("","-","--"):
        return "SOURCE_MISSING_NOT_ZERO"
    decimal_source_string(s)
    return "SOURCE_NUMERIC_REPORTED"


def pin_original_archive(b):
    if original.sha(b)!=PINNED_ORIGINAL_ZIP_SHA:
        raise ValueError("Pinned owner-private 123-event source ZIP SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if z.testzip() is not None:
            raise ValueError("Source original member CRC mismatch")
        expected={"manifest.json","quality_gate.json","inventory.csv"}|{
            e["filename"] for e in original.SOURCES
        }
        if set(z.namelist())!=expected:
            raise ValueError("Frozen OGD three-source file inventory unexpected")
        manifest=json.loads(z.read("manifest.json"))
        gate=json.loads(z.read("quality_gate.json"))
        if (manifest.get("schema")!=original.SCHEMA or
            manifest.get("dataset_specific_OGD_v1_license")!=original.LICENSE_NAME or
            manifest.get("license_url")!=original.LICENSE_URL or
            manifest.get("exact_requests_per_source")!=1 or
            gate!=original.gate_for(manifest["sources"]) or
            gate["status"]!="STOP_REVIEW_REQUIRED" or
            len(manifest["sources"])!=3):
            raise ValueError("Official source OGD licence or original PIT gate mismatch")
        source_raw={}
        for spec,item in zip(original.SOURCES,manifest["sources"]):
            for field in ("market","purpose","dataset_id","portal","url","filename"):
                if spec[field]!=item.get(field):
                    raise ValueError("Frozen original official dataset identity different")
            if item["source_state"]!="SOURCE_STRUCTURE_OBSERVED":
                raise ValueError("Frozen original provider source not structurally observed")
            raw=z.read(spec["filename"])
            if (len(raw)!=item["raw_bytes"] or original.sha(raw)!=item["raw_sha256"] or
                original.record_inventory(raw,spec)!=item["summary"] or
                item["summary"]["records"]!=SOURCE_COUNT[spec["dataset_id"]]):
                raise ValueError("Frozen original official raw bytes/date/row count SHA mismatch")
            source_raw[spec["dataset_id"]]=raw
        inv=z.read("inventory.csv")
        if (len(inv)!=manifest["inventory_csv_bytes"] or
            original.sha(inv)!=manifest["inventory_csv_sha256"] or
            original.inventory_csv(manifest["sources"])!=inv):
            raise ValueError("Original cross-source rights and field inventory differs")
    return source_raw,manifest


def normalized_record(record,spec,row_idx,source_sha,collected_at):
    did=spec["dataset_id"]
    get=lambda key:record.get(key,"") if key else ""
    date_field=SOURCE_DATE_FIELD[did]
    code_field=SOURCE_CODE_FIELD[did]
    name_field=SOURCE_NAME_FIELD[did]
    kind_field=SOURCE_EVENT_TYPE_FIELD[did]
    for name in (date_field,code_field,name_field,kind_field,"CashDividend"):
        if name not in record:
            raise ValueError("Actual source had missing original event date/code/kind fields")
    event_day=original.parse_source_day(get(date_field))
    if not event_day:
        raise ValueError("Official source event date cannot be parsed without guessing")
    code=str(get(code_field)).strip()
    name=str(get(name_field)).strip()
    event_kind=str(get(kind_field)).strip()
    if not code or not name or not event_kind:
        raise ValueError("Official ex-rights issuer code/name/category absent")
    return {
        "original_ogd_dataset_id":did,
        "market":spec["market"],
        "source_event_kind":spec["purpose"],
        "source_original_row_number":row_idx,
        "source_event_date":event_day,
        "source_security_code":code,
        "source_security_name":name,
        "source_ex_right_or_dividend_category":event_kind,
        "source_cash_dividend_raw":decimal_source_string(get("CashDividend")),
        "source_cash_dividend_source_state":cash_source_state(get("CashDividend")),
        "source_stock_distribution_ratio_raw":decimal_source_string(
            get(SOURCE_RATIO_FIELD[did])),
        "source_stock_dividend_per_thousand_raw":decimal_source_string(
            get(SOURCE_STOCK_PER_THOUSAND_FIELD[did])),
        "source_subscription_quantity_or_ratio_raw":decimal_source_string(
            get(SOURCE_SUBSCRIPTION_FIELD[did])),
        "source_ex_rights_reference_price_raw":decimal_source_string(
            get(SOURCE_REFERENCE_FIELD[did])),
        "source_original_row_json":json.dumps(record,sort_keys=True,
                                               ensure_ascii=False,separators=(",",":")),
        "source_original_SHA256":source_sha,
        "source_collected_at_utc":collected_at,
        "original_historic_decision_public_known_at_verified":False,
        "original_stable_PIT_issuer_ordinary_share_verified":False,
        "original_entitlement_record_and_payment_verified":False,
        "source_reference_vs_actual_economic_cashflow_verified":False,
    }


def csv_bytes(rows):
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=COLUMNS,lineterminator="\n")
    writer.writeheader()
    for row in rows:
        if set(row)!=set(COLUMNS):
            raise ValueError("Undocumented provider or derived P0 rights column")
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def derived_outputs(archive_bytes):
    source_raw,manifest=pin_original_archive(archive_bytes)
    rows=[]
    counts={}
    date_ranges={}
    pending_counts={}
    for spec,item in zip(original.SOURCES,manifest["sources"]):
        did=spec["dataset_id"]
        arr=json.loads(source_raw[did].decode("utf-8-sig"))
        events=[normalized_record(row,spec,i,item["raw_sha256"],
                                  manifest["retrieved_at_utc"])
                for i,row in enumerate(arr)]
        event_dates=sorted({e["source_event_date"] for e in events})
        dates=(min(event_dates),max(event_dates))
        pending_count=sum(
            ev["source_cash_dividend_source_state"]=="PENDING_SOURCE_ANNOUNCEMENT"
            for ev in events
        )
        if (len(events)!=SOURCE_COUNT[did] or
            dates!=EXPECTED_MIN_MAX[did] or
            pending_count!=EXPECTED_PENDING_CASH[did]):
            raise ValueError("Original source event dates/counts or cash pending states differ")
        pending_counts[did]=pending_count
        counts[did]=len(events)
        date_ranges[did]={"min":dates[0],"max":dates[1]}
        rows+=events
    rows.sort(key=lambda r:(r["source_event_date"],r["market"],
                            r["original_ogd_dataset_id"],
                            r["source_security_code"],r["source_original_row_number"]))
    if len(rows)!=123:
        raise ValueError("Actual 2026 source total 123 exact original events changed")
    data=csv_bytes(rows)
    summary={
        "schema":SCHEMA,
        "source_original_GitHub_private_artifact_id":SOURCE_ARTIFACT_ID,
        "source_original_archive_sha256":PINNED_ORIGINAL_ZIP_SHA,
        "source_OGD_license":original.LICENSE_NAME,
        "source_OGD_license_url":original.LICENSE_URL,
        "source_UTC_collected_at":manifest["retrieved_at_utc"],
        "source_three_venue_tables":counts,
        "source_cash_pending_announcement_rows_by_source":pending_counts,
        "source_cash_zero_not_equivalent_missing_or_pending":True,
        "original_source_event_date_ranges":date_ranges,
        "derived_csv_sha256":original.sha(data),
        "derived_csv_bytes":len(data),
        "derived_event_rows":len(rows),
        "historic_time_asof_T_announcement_and_actual_pay_entitlement_verified":False,
        "complete_2006_2026_TWSE_TPEX_common_equity_actions":False,
        "no_provider_GET_or_paid_API_in_this_offline_job":True,
    }
    quality={
        "status":"STOP_REVIEW_REQUIRED",
        "exact_original_frozen_event_and_lifecycle_source_rows":123,
        "original_TPEX_preview_cash_dividend_not_yet_announced_rows":41,
        "unannounced_cash_not_zero_or_actual_entitlement":True,
        "all_source_dates_preserved_without_2026_11_13_TPEX_guessing":True,
        "no_historic_available_at_T_known_at":True,
        "ordinary_stock_and_historic_issuer_PIT":"NOT_VERIFIED",
        "ex_rights_cash_payment_record_entitlement":"NOT_VERIFIED",
        "delisted_or_merged_corporate_actions_2006_2026":"NOT_VERIFIED",
        "all_market_500_valid_daily_bar_warmup":"NOT_VERIFIED",
        "after_cost_executable_R_swing_exit":"NOT_COMPUTED",
    }
    return {FILENAME:data,"manifest.json":original.canonical(summary),
            "quality_gate.json":original.canonical(quality)}


def run(zip_path:Path,out:Path,verify=False):
    files=derived_outputs(zip_path.read_bytes())
    if verify:
        if not out.is_dir() or out.is_symlink():
            raise ValueError("Missing normalized 123 event archive")
        if {p.name for p in out.iterdir()}!=set(files):
            raise ValueError("Observed event source-derived file inventory mismatch")
        for name,expected in files.items():
            p=out/name
            if p.is_symlink() or not p.is_file() or p.read_bytes()!=expected:
                raise ValueError("Derived event rows/manifest source SHA mismatch "+name)
    else:
        out.mkdir(parents=True,exist_ok=False)
        for name,b in files.items():
            (out/name).write_bytes(b)
    m=json.loads(files["manifest.json"])
    return {
        "actual_source_event_rows":m["derived_event_rows"],
        "source_dataset_counts":m["source_three_venue_tables"],
        "source_pending_cash_announcements":m["source_cash_pending_announcement_rows_by_source"],
        "actual_event_date_ranges":m["original_source_event_date_ranges"],
        "realized_R_entitlement_verified":False,
        "P0_status":"STOP_REVIEW_REQUIRED",
        "verified_offline_replay":verify,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    print(json.dumps(run(args.source_zip,args.out,args.verify),
                     ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
