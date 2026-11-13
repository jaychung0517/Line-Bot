"""P0 source: ONE CBC official public-licensed EG27M01 historic monthly dataset.

The CBC official API returns the ENTIRE monthly market-level historical table.
This is NOT TWSE/TPEx per-issuer daily OHLCV and NOT an as-of released PIT
feature! Obtain a single original byte-identical source, with its published
OGD-1.0 website attribution, and cryptographically verify independent restore.
No market provider credentials, bulk requests, retries on access denial, orders.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
import urllib.error
import urllib.request

SCHEMA="P0_CBC_OFFICIAL_EG27M01_STOCK_MARKET_MONTHLY_FULL_HISTORY_V1"
DATASET="https://data.gov.tw/dataset/10804"
API_GUIDE="https://cpx.cbc.gov.tw/Data/ExportToAPIInfo"
SOURCE="https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EG27M01"
LICENSE="https://cpx.cbc.gov.tw/Tree/PublicStatement"
LICENSE_VERSION="政府資料開放授權條款－第1版"
ORIGINAL="original_public_licensed_cbc_eg27m01.json"
MAX_BYTES=8*1024*1024


def canonical(obj):
    return (json.dumps(obj,ensure_ascii=False,sort_keys=True,
                       separators=(",",":"))+"\n").encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def schema_and_time_coverage(raw):
    if not raw or len(raw)>MAX_BYTES or raw.lstrip()[:1]==b"<":
        raise ValueError("CBC resource missing/HTML/oversize")
    o=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(o,dict):
        raise ValueError("CBC official API outer JSON must be dictionary")
    normalized={str(k).lower():k for k in o}
    if not {"header","dataset","structure"}.issubset(normalized):
        raise ValueError("CBC documented Header/DataSet/Structure is absent")
    sub=o[normalized["dataset"]]
    if not isinstance(sub,(list,dict)) or len(sub)==0:
        raise ValueError("CBC documented DataSet contains no records")
    if not isinstance(o[normalized["structure"]],(dict,list)):
        raise ValueError("CBC Structure dimension metadata invalid")
    if not isinstance(o[normalized["header"]],(dict,list)):
        raise ValueError("CBC Header metadata invalid")

    # Date extraction is provisional; a structurally valid JSON table does not
    # imply that each detected number is a monthly observation. Never count
    # a month without a documented source-value pairing.
    year_month_candidates=set()
    periods_regex=re.compile(r"^(19[89][0-9]|20[0-3][0-9])[-/.]?(0[1-9]|1[0-2])$")
    def visit(value,depth=0):
        if depth>14:
            raise ValueError("Unexpectedly nested CBC month table")
        if isinstance(value,dict):
            for k,v in value.items():
                if str(k).strip().lower() in ("period","date","time","month","期間","月","年月"):
                    period=str(v).strip()
                    match=periods_regex.fullmatch(period)
                    if match:
                        year_month_candidates.add(match.group(1)+"-"+match.group(2))
                if isinstance(v,(dict,list)):
                    visit(v,depth+1)
        elif isinstance(value,list):
            if len(value)>100000:
                raise ValueError("CBC source array unexpectedly huge")
            for el in value:
                if isinstance(el,(dict,list)):
                    visit(el,depth+1)
    visit(sub)
    return {
        "documented_API_Header_DataSet_Structure_present":True,
        "top_level_original_keys":sorted(map(str,o.keys())),
        "dataset_container_type":type(sub).__name__,
        "dataset_container_top_level_count":len(sub),
        "structure_container_type":type(o[normalized["structure"]]).__name__,
        "source_candidate_month_tokens_from_explicit_period_fields":len(year_month_candidates),
        "source_candidate_min_month":min(year_month_candidates) if year_month_candidates else None,
        "source_candidate_max_month":max(year_month_candidates) if year_month_candidates else None,
        "all_1987_through_2026_months_confirmed_by_values":False,
        "series_names_and_numeric_value_mapping_verified":False,
        "monthly_release_timestamp_asof_historic_T_verified":False,
        "source_contains_no_per_issuer_daily_OHLCV":True,
    }


def read_one_official(*, opener=urllib.request.urlopen):
    request=urllib.request.Request(SOURCE,headers={
        "User-Agent":"TWVolumeP0OfficialCBCSingleMonthlyOGDLResource/1.0",
        "Accept":"application/json",
    })
    # Intentional exactly one authorized GET. Do not circumvent 403/429/WAF.
    with opener(request,timeout=24) as response:
        final=response.geturl() if hasattr(response,"geturl") else SOURCE
        if final!=SOURCE:
            raise ValueError("CBC API redirected away from exact documented public URL")
        raw=response.read(MAX_BYTES+1)
    return raw


def create(out:Path, *, getter=read_one_official, now=None):
    out.mkdir(parents=True,exist_ok=False)
    retrieved=(now or datetime.now(timezone.utc)).isoformat()
    if datetime.fromisoformat(retrieved).utcoffset() is None:
        raise ValueError("CBC retrieval must be time-zone aware")
    manifest={
        "schema":SCHEMA,
        "source_authority":"中央銀行｜中央銀行統計資料庫",
        "government_OGD_dataset_10804":DATASET,
        "official_API_documentation":API_GUIDE,
        "official_EG27M01_monthly_source":SOURCE,
        "source_site_open_license":LICENSE,
        "source_site_license_version":LICENSE_VERSION,
        "original_source_retrieved_at_utc":retrieved,
        "source_request_count":1,
        "original_source_sha256":None,"original_source_bytes":None,
        "source_status":"NOT_OBSERVED",
        "coverage":None,
        "no_bulk_history_or_stock_trading_requests":True,
        "source_only_monthly_market_aggregate_not_daily_issuer_price":True,
        "no_predictive_or_R_swing_backtest_results":True,
    }
    try:
        raw=getter()
        if not isinstance(raw,bytes) or not raw or len(raw)>MAX_BYTES:
            raise ValueError("CBC licensed original byte response empty or oversize")
        (out/ORIGINAL).write_bytes(raw)
        manifest["original_source_sha256"]=digest(raw)
        manifest["original_source_bytes"]=len(raw)
        try:
            manifest["coverage"]=schema_and_time_coverage(raw)
            manifest["source_status"]="STRUCTURED_SOURCE_OBSERVED"
        except (ValueError,TypeError,UnicodeError,json.JSONDecodeError) as e:
            manifest["source_status"]="SOURCE_SCHEMA_UNVERIFIED"
            manifest["source_validation_error"]=type(e).__name__+": "+str(e)[:160]
    except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,OSError,ValueError) as e:
        manifest["source_status"]="SOURCE_ACCESS_UNAVAILABLE"
        manifest["source_validation_error"]=type(e).__name__+": "+str(e)[:160]
    (out/"manifest.json").write_bytes(canonical(manifest))
    (out/"quality_gate.json").write_bytes(canonical({
        "status":"STOP_REVIEW_REQUIRED",
        "source_status":manifest["source_status"],
        "source_raw_SHA_verified_in_first_job":bool(manifest["original_source_sha256"]),
        "original_market_level_historical_monthly_PIT_RELEASE":"NOT_VERIFIED",
        "all_stock_2006_to_2026_daily_500bar_coverage":"NOT_VERIFIED",
        "issuer_PIT_delisted_ordinary_stock_universe":"NOT_VERIFIED",
        "corporate_actions_and_cash_entitlements":"NOT_VERIFIED",
        "dynamic_R_swing_after_cost_PnL":"NOT_COMPUTED",
    }))
    return manifest


def verify(out:Path):
    m=json.loads((out/"manifest.json").read_bytes())
    gate=json.loads((out/"quality_gate.json").read_bytes())
    if any(m.get(k)!=v for k,v in {
        "schema":SCHEMA,"government_OGD_dataset_10804":DATASET,
        "official_API_documentation":API_GUIDE,
        "official_EG27M01_monthly_source":SOURCE,
        "source_site_open_license":LICENSE,
        "source_site_license_version":LICENSE_VERSION,
        "source_request_count":1}.items()):
        raise ValueError("CBC original authority/license/source identity mismatch")
    p=out/ORIGINAL
    if m["original_source_sha256"] is not None:
        if not p.is_file() or p.is_symlink():
            raise ValueError("CBC original source missing")
        b=p.read_bytes()
        if len(b)!=m["original_source_bytes"] or digest(b)!=m["original_source_sha256"]:
            raise ValueError("CBC original source SHA or bytes changed")
        if m["source_status"]=="STRUCTURED_SOURCE_OBSERVED" and schema_and_time_coverage(b)!=m["coverage"]:
            raise ValueError("CBC original historical month coverage replay differs")
        if m["source_status"]=="SOURCE_SCHEMA_UNVERIFIED":
            try:
                schema_and_time_coverage(b)
            except Exception:
                pass
            else:
                raise ValueError("CBC source claimed schema unverified despite valid parse")
    elif p.exists():
        raise ValueError("CBC source file exists despite no source SHA manifest")
    if (gate.get("status")!="STOP_REVIEW_REQUIRED" or
        gate.get("source_status")!=m["source_status"] or
        gate.get("source_raw_SHA_verified_in_first_job")!=bool(m["original_source_sha256"]) or
        gate.get("all_stock_2006_to_2026_daily_500bar_coverage")!="NOT_VERIFIED"):
        raise ValueError("CBC source falsely promoted to full-market market PIT")
    return {
        "raw_SHA_verified":m["original_source_sha256"] is not None,
        "source_status":m["source_status"],
        "coverage":m.get("coverage"),
        "full_2006_2026_stock_daily_history":False,
        "gate_status":"STOP_REVIEW_REQUIRED",
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--verify",action="store_true")
    args=parser.parse_args()
    outcome=verify(args.out) if args.verify else create(args.out)
    print(json.dumps(outcome,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
