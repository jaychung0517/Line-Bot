"""Reparse REAL 473-source-month CBC market aggregate, fully offline.

Original CBC site is openly OGD-v1 licensed and original API was fetched in
the prior private artifact only ONCE. This step reuses the exact 23,575-byte
owner-private GitHub ZIP SHA (no provider HTTP). The CBC JSON documented
Header/DataSet/Structure conceptual schema is actually `meta`, `data.dataSets`,
`data.structure` in the observed real source. Preserve as-published period,
numeric precision and '-' missingness, no guessed release timestamp or PIT.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

ORIGINAL_PRIVATE_ZIP_SHA="b28b823807eabacfa5658ad8999676e49cdbb3ac3162c9465415c345086eed0f"
ORIGINAL_CBC_JSON_SHA="918340861909baa2083effbe19691c69ed30f6f27b50a34995efe9f2cf15405f"
SOURCE_PUBLIC="https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EG27M01"
SOURCE_LICENSE="https://cpx.cbc.gov.tw/Tree/PublicStatement"
SOURCE_LICENSE_VERSION="政府資料開放授權條款－第1版"
SCHEMA="P0_CBC_EG27M01_REAL_473_MONTHS_OFFLINE_DECODE_V1"
FIRST_MONTH="1987-05"
LAST_MONTH="2026-09"
EXPECTED_MONTH_COUNT=473
METRIC_NAMES=(
    "listed_company_count",
    "listed_par_value_million_twd",
    "listed_market_cap_million_twd",
    "listed_turnover_million_twd",
    "listed_daily_average_turnover_million_twd",
    "taiex_weighted_price_index_month",
)
RAW_NAMES=(
    "上市股票-公司家數",
    "上市股票-總面額",
    "上市股票-總市值",
    "上市股票-總成交值",
    "上市股票-日平均成交值",
    "加權平均股價指數",
)
OUTPUT_FIELDS=("period_month", "source_original_sha256") + tuple(
    col for metric in METRIC_NAMES for col in (metric+"_raw",metric+"_yoy_pct")
)


def sha(value:bytes)->str:
    return hashlib.sha256(value).hexdigest()


def canonical(obj)->bytes:
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,
                       separators=(",",":"))+"\n").encode("utf-8")


def to_month_period(raw)->str:
    m=re.fullmatch(r"(19[89][0-9]|20[0-3][0-9])M(0[1-9]|1[0-2])",str(raw))
    if not m:
        raise ValueError("Unrecognized real CBC YYYYMMM source period")
    return m.group(1)+"-"+m.group(2)


def successor(month:str)->str:
    y,m=map(int,month.split("-"))
    return f"{y+1:04d}-01" if m==12 else f"{y:04d}-{m+1:02d}"


def source_decimal(value, *, allow_negative):
    text=str(value).strip().replace(",","")
    if text in ("-",""):
        return ""
    try:
        d=Decimal(text)
    except (InvalidOperation,ValueError) as e:
        raise ValueError("CBC source observation not numeric or missing marker") from e
    if not d.is_finite() or (not allow_negative and d<0):
        raise ValueError("CBC raw month observation invalid value")
    return format(d,"f")


def decode_source(raw:bytes)->tuple[list[dict],dict]:
    if not raw or sha(raw)!=ORIGINAL_CBC_JSON_SHA:
        raise ValueError("Actual independently archived 2026 CBC original SHA changed")
    return decode_unpinned_fixture(raw)


def decode_unpinned_fixture(raw:bytes)->tuple[list[dict],dict]:
    o=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(o,dict) or set(o)!={"meta","data"}:
        raise ValueError("Real CBC source JSON must contain precisely meta/data")
    meta=o["meta"]
    payload=o["data"]
    if (not isinstance(meta,dict) or
        meta.get("filename")!="EG27M01.px" or
        meta.get("matrix")!="EG27" or
        meta.get("sender")!="中央銀行" or
        not isinstance(payload,dict) or set(payload)!={"dataSets","structure"}):
        raise ValueError("CBC real source authority/matrix/structure mismatch")
    source=payload["dataSets"]
    structure=payload["structure"]
    if not isinstance(source,list) or not isinstance(structure,dict):
        raise ValueError("CBC monthly data or source dimensions missing")
    if set(structure)!={"Table1","Table2"} or (
        [x.get("data") for x in structure["Table1"]] != list(RAW_NAMES)
        or [x.get("data") for x in structure["Table2"]] != ["原始值","年增率"]
    ):
        raise ValueError("CBC six metrics and raw/yoy source-dimension order drift")
    if len(source)==0 or len(source)>500:
        raise ValueError("CBC original month row count not plausible")
    output=[]
    gaps=[]
    seen=set()
    prev=None
    missing=Counter()
    original_years=Counter()
    for src in source:
        if not isinstance(src,list) or len(src)!=13:
            raise ValueError("CBC source month record must be 1 period plus six raw/yoy pairs")
        month=to_month_period(src[0])
        if month in seen or (prev is not None and month!=successor(prev)):
            raise ValueError("CBC source repeated or missing calendar month")
        seen.add(month)
        original_years[month[:4]]+=1
        row={"period_month":month,"source_original_sha256":ORIGINAL_CBC_JSON_SHA}
        for i,metric in enumerate(METRIC_NAMES):
            raw_val=source_decimal(src[1+i*2],allow_negative=False)
            yoy_val=source_decimal(src[2+i*2],allow_negative=True)
            if raw_val=="":
                missing[metric+"_raw"]+=1
            if yoy_val=="":
                missing[metric+"_yoy_pct"]+=1
            row[metric+"_raw"]=raw_val
            row[metric+"_yoy_pct"]=yoy_val
        if not row["taiex_weighted_price_index_month_raw"]:
            raise ValueError("Monthly index level source value absent")
        output.append(row)
        prev=month
    summary={
        "record_count":len(output),
        "observed_first_month":output[0]["period_month"],
        "observed_last_month":output[-1]["period_month"],
        "observed_source_years":dict(sorted(original_years.items())),
        "source_month_series_consecutive_without_missing_month":True,
        "source_2017_2026_months":sum("2017-01"<=r["period_month"]<="2026-12" for r in output),
        "missing_source_fields":dict(sorted(missing.items())),
        "monthly_columns_from_actual_six_source_metrics_and_yoy":list(OUTPUT_FIELDS),
        "source_last_updated":str(meta.get("last_updated","")),
        "source_original_matrix":"EG27",
        "no_verified_historic_monthly_release_known_at_dates":True,
        "cannot_use_current_revised_monthly_statistic_as_historic_T_signal":True,
        "not_individual_TWSE_TPEX_stock_daily_prices":True,
    }
    return output,summary


def source_from_pinned_zip(original_zip:bytes)->tuple[bytes,dict]:
    if sha(original_zip)!=ORIGINAL_PRIVATE_ZIP_SHA:
        raise ValueError("Frozen owner-private original CBC archive ZIP SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(original_zip)) as z:
        if z.testzip() is not None:
            raise ValueError("Original CBC source archive member CRC failure")
        expected={"original_public_licensed_cbc_eg27m01.json","manifest.json","quality_gate.json"}
        if set(z.namelist())!=expected:
            raise ValueError("Unrecognized original CBC artifact member inventory")
        m=json.loads(z.read("manifest.json"))
        gate=json.loads(z.read("quality_gate.json"))
        raw=z.read("original_public_licensed_cbc_eg27m01.json")
    if (m.get("official_EG27M01_monthly_source")!=SOURCE_PUBLIC or
        m.get("source_site_open_license")!=SOURCE_LICENSE or
        m.get("source_site_license_version")!=SOURCE_LICENSE_VERSION or
        m.get("source_request_count")!=1 or
        m.get("original_source_sha256")!=ORIGINAL_CBC_JSON_SHA or
        m.get("original_source_bytes")!=len(raw) or
        gate.get("status")!="STOP_REVIEW_REQUIRED" or
        sha(raw)!=ORIGINAL_CBC_JSON_SHA):
        raise ValueError("Original official CBC source licensing and raw price-range admission changed")
    return raw,m


def csv_blob(rows:list[dict])->bytes:
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=OUTPUT_FIELDS,lineterminator="\n")
    writer.writeheader()
    for r in rows:
        if set(r)!=set(OUTPUT_FIELDS):
            raise ValueError("Unexpected historic ticker, event time, or source metric")
        writer.writerow(r)
    return buf.getvalue().encode("utf-8")


def outputs(original_zip:bytes)->dict[str,bytes]:
    raw,source_manifest=source_from_pinned_zip(original_zip)
    rows,stats=decode_source(raw)
    if (len(rows)!=EXPECTED_MONTH_COUNT or
        stats["observed_first_month"]!=FIRST_MONTH or
        stats["observed_last_month"]!=LAST_MONTH or
        stats["source_month_series_consecutive_without_missing_month"] is not True):
        raise ValueError("Frozen CBC 1987–2026 genuine complete monthly source period changed")
    blob=csv_blob(rows)
    manifest={
        "schema":SCHEMA,
        "official_source":"中央銀行 / CBC official historical stock market monthly metrics",
        "source_license_OGD_v1":SOURCE_LICENSE,
        "source_original_json_SHA256":ORIGINAL_CBC_JSON_SHA,
        "source_original_private_zip_SHA256":ORIGINAL_PRIVATE_ZIP_SHA,
        "source_original_UTC_timestamp":source_manifest["original_source_retrieved_at_utc"],
        "raw_month_source_1987_2026":stats,
        "normalized_market_level_csv_sha256":sha(blob),
        "normalized_market_level_csv_bytes":len(blob),
        "normalized_months":len(rows),
        "normalization_not_investable_daily_market_prices":True,
        "source_revision_not_historic_point_in_time":True,
        "no_provider_market_HTTP_or_private_brokerage_secrets_used":True,
        "daily_issuer_universe_corporate_actions_unverified":True,
    }
    quality={
        "status":"STOP_REVIEW_REQUIRED",
        "real_cbc_473_month_record_source_1987_05_to_2026_09_SHA_VERIFIED":True,
        "historical_monthly_market_aggregate_verified":True,
        "daily_2006_to_2026_TWSE_TPEX_universe_including_delisted":"NOT_VERIFIED",
        "real_historic_market_release_timestamp_PIT":"NOT_VERIFIED",
        "500_valid_daily_source_bars_for_each_stock":"NOT_VERIFIED",
        "historic_corporate_actions_ex_date_record_payment_cash":"NOT_VERIFIED",
        "dynamic_R_after_cost_swing_return":"NOT_COMPUTED",
    }
    return {
        "cbc_eg27m01_1987_2026_monthly_market_aggregate.csv":blob,
        "manifest.json":canonical(manifest),
        "quality_gate.json":canonical(quality),
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    files=outputs(args.original_zip.read_bytes())
    if args.verify:
        for name,blob in files.items():
            p=args.out/name
            if p.is_symlink() or not p.is_file() or p.read_bytes()!=blob:
                raise ValueError("Independent monthly source byte-exact derivation mismatch")
    else:
        args.out.mkdir(parents=True,exist_ok=False)
        for name,blob in files.items():
            (args.out/name).write_bytes(blob)
    m=json.loads(files["manifest.json"])
    print(json.dumps({
        "source_months":m["normalized_months"],
        "first":m["raw_month_source_1987_2026"]["observed_first_month"],
        "last":m["raw_month_source_1987_2026"]["observed_last_month"],
        "source_licence":"CBC website OGDL1.0",
        "derived_source_verified_against_immutable_original":True,
        "daily_issuer_price_history_completed":False,
        "independent_replay":args.verify,
    },ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
