"""TWO bounded, individually government-open-data licensed market-index source checks.

Each original resource linked from its own exact data.gov.tw dataset. This
module is an evidence/coverage audit, NOT a completed 2006-2025 trading
calendar. Rows with a positive price index provide only dated index evidence;
missing rows never mean CLOSED; index rows do not prove issuer execution.

No market-price scraping, no alternate urls/cookies/captcha/retries. Read
source bytes privately and verify exact response/attribution/coverage offline.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

SCHEMA = "TW_TWSE_TPEX_OGD_INDEX_ONLY_DATED_SOURCE_COVERAGE_V1"
SOURCES = (
    {
        "venue":"TWSE", "dataset_id":"11755",
        "dataset_page":"https://data.gov.tw/dataset/11755",
        "resource":"https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?response=open_data",
        "path":"original_government_index_sources/twse_11755_original.csv",
        "date_names":("日期","Date","date","資料日期"),
        "close_names":("收盤指數","收盤價","收盤","Closing Index","收市"),
    },
    {
        "venue":"TPEX", "dataset_id":"11391",
        "dataset_page":"https://data.gov.tw/dataset/11391",
        "resource":"https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?response=data",
        "path":"original_government_index_sources/tpex_11391_original.data",
        "date_names":("資料日期","日期","Date","date"),
        "close_names":("收市","收盤","收盤指數","收盤價","收市價"),
    },
)
DATASET_LICENSE="政府資料開放授權條款－第1版"
LICENSE_URL="https://data.gov.tw/license"
MAX_BYTES=2_000_000

def sha(b:bytes)->str:
    return hashlib.sha256(b).hexdigest()

def canon(x)->bytes:
    return (json.dumps(x,sort_keys=True,ensure_ascii=False,
                       separators=(",",":"))+"\n").encode("utf-8")

def date_str(s:str)->str:
    text=s.strip()
    # Reject ambiguous digits instead of interpreting a year from a weekday.
    m=re.fullmatch(r"([0-9]{4})[-/]?([0-9]{2})[-/]?([0-9]{2})",text)
    if m:
        y=int(m.group(1))
    else:
        m=re.fullmatch(r"([0-9]{2,3})[-/]?([0-9]{2})[-/]?([0-9]{2})",text)
        if not m:
            raise ValueError("Unsupported original government index date representation")
        y=1911+int(m.group(1))
    if not (1990<=y<=2035):
        raise ValueError("Date outside preregistered realistic market index range")
    return date(y,int(m.group(2)),int(m.group(3))).isoformat()

def headers_and_rows(raw:bytes,source:dict)->list[dict]:
    if not raw or len(raw)>MAX_BYTES:
        raise ValueError("Original licensed government source empty or exceeds byte limit")
    try:
        decoded=raw.decode("utf-8-sig")
    except UnicodeError as e:
        raise ValueError("Original licensed source is not UTF-8; never guess character encoding") from e
    if "<html" in decoded.lower()[:512]:
        raise ValueError("Server returned HTML, not an index resource")
    if decoded.lstrip().startswith(("{","[")):
        try:
            obj=json.loads(decoded)
        except ValueError as e:
            raise ValueError("Invalid licensed government index JSON") from e
        if isinstance(obj,dict) and isinstance(obj.get("tables"),list):
            data=[]
            for t in obj["tables"]:
                if isinstance(t,dict) and isinstance(t.get("fields"),list) and isinstance(t.get("data"),list):
                    data.extend([t["fields"]]+t["data"])
                    break
        elif isinstance(obj,list) and obj and isinstance(obj[0],dict):
            data=[list(obj[0])]+[list(r.get(k) for k in obj[0]) for r in obj]
        else:
            raise ValueError("Unknown index JSON schema; do not guess columns")
    else:
        data=list(csv.reader(io.StringIO(decoded,newline="")))
    iheader=None; dc=None; cc=None
    for i,row in enumerate(data[:10]):
        if not isinstance(row,list):
            continue
        cols=[str(c).strip().lstrip("\ufeff") for c in row]
        ds=[j for j,c in enumerate(cols) if c in source["date_names"]]
        cs=[j for j,c in enumerate(cols) if c in source["close_names"]]
        if len(ds)==1 and len(cs)==1 and ds[0]!=cs[0]:
            iheader=i;dc=ds[0];cc=cs[0];break
    if iheader is None:
        raise ValueError("Licensed index date/close source columns absent or ambiguous")
    result=[]
    for row in data[iheader+1:]:
        if not isinstance(row,list) or not row or all(not str(x).strip() for x in row):
            continue
        if len(row)<=max(dc,cc):
            raise ValueError("Index row missing expected date/close columns")
        day=date_str(str(row[dc]))
        v=str(row[cc]).replace(",","").strip()
        try:
            index=float(v)
        except (ValueError,TypeError) as e:
            raise ValueError("Government index close is not a real price") from e
        if not math.isfinite(index) or index<=0:
            raise ValueError("Government index close nonpositive/nonfinite, no date confirmation")
        result.append({"day":day,"index_close":index})
    if not result:
        raise ValueError("No dated positive-index original source rows")
    if len(set(x["day"] for x in result))!=len(result):
        raise ValueError("Same source reports duplicate dates, cannot certify")
    return result

def coverage(raw:bytes,source:dict)->dict:
    rows=headers_and_rows(raw,source)
    days=[r["day"] for r in rows]
    per_year=dict(sorted(Counter(day[:4] for day in days).items()))
    historic={str(y):per_year.get(str(y),0) for y in range(2006,2026)}
    covered=sum(x>0 for x in historic.values())
    first=min(days); last=max(days)
    return {
        "venue":source["venue"],"raw_index_row_count":len(rows),
        "first_observed_index_day":first,"last_observed_index_day":last,
        "observed_source_year_counts":per_year,
        "historic_years_2006_2025_with_at_least_one_index_row":covered,
        "historic_2006_2025_index_row_counts":historic,
        "all_20_historic_years_have_at_least_one_index_row":covered==20,
        "every_index_row_is_a_source_observation_not_a_broker_fill":True,
        "missing_dates_are_UNKNOWN_not_verified_CLOSED":True,
        "all_2006_2025_open_sessions_and_nontrading_dates_proven":False,
        "other_venue_calendar_or_issuer_daily_trading_proven":False,
        "original_index_release_time_asof_historic_T_proven":False,
    }

def request(source:dict,getter=None)->tuple[int,bytes]:
    if getter is not None:
        return getter(source["resource"])
    url=source["resource"]
    r=urllib.request.Request(url,headers={
        "User-Agent":"ODG-v1-licensed-market-index-two-original-resources-audit/1.0",
        "Accept":"text/csv,application/json;q=0.9,*/*;q=0.2",
    })
    with urllib.request.urlopen(r,timeout=22) as f:
        redirect=urllib.parse.urlsplit(f.geturl())
        expected=urllib.parse.urlsplit(url)
        if redirect.scheme!="https" or redirect.hostname!=expected.hostname or redirect.path!=expected.path:
            raise ValueError("Source redirected outside exact government-linked resource")
        return f.status,f.read(MAX_BYTES+1)

def build(root:Path, *, getter=None, pause=time.sleep, acquired_utc=None)->dict:
    if root.exists():
        raise ValueError("Never overwrite previously archived original OGD source")
    root.mkdir(parents=True,exist_ok=False)
    if acquired_utc is None:
        acquired_utc=datetime.now(timezone.utc).isoformat()
    if datetime.fromisoformat(acquired_utc).utcoffset() is None:
        raise ValueError("Government source retrieval timestamp must be timezone aware")
    records=[];halt=False
    for src in SOURCES:
        rec={
            "dataset_id":src["dataset_id"],"venue":src["venue"],
            "dataset_page":src["dataset_page"],"original_resource_url":src["resource"],
            "source_specific_license":DATASET_LICENSE,
            "license_url":LICENSE_URL,
            "original_source_path":None,
            "http_status":None,"original_sha256":None,"original_bytes":None,
            "retrieval_timestamp":acquired_utc,
            "coverage_state":"SOURCE_NOT_VERIFIED",
            "coverage":None,"error_kind":None,
        }
        if halt:
            rec["coverage_state"]="SKIPPED_AFTER_SOURCE_ACCESS_BLOCK"
            records.append(rec);continue
        try:
            status,body=request(src,getter)
            rec["http_status"]=status
            if status in (403,429):
                rec["coverage_state"]="SOURCE_ACCESS_BLOCKED_STOP_NO_RETRY";halt=True
            elif status!=200:
                rec["coverage_state"]="SOURCE_HTTP_NON200_UNVERIFIED"
            elif len(body)>MAX_BYTES:
                rec["coverage_state"]="SOURCE_OVERSIZE_UNVERIFIED"
            else:
                path=root/src["path"];path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(body)
                rec["original_source_path"]=src["path"]
                rec["original_sha256"]=sha(body);rec["original_bytes"]=len(body)
                try:
                    rec["coverage"]=coverage(body,src)
                    rec["coverage_state"]="PARSED_ORIGINAL_INDEX_DATED_OBSERVATIONS_ONLY"
                except (UnicodeError,ValueError) as e:
                    rec["coverage_state"]="SOURCE_FORMAT_UNVERIFIED"
                    rec["error_kind"]=type(e).__name__
        except urllib.error.HTTPError as e:
            rec["http_status"]=e.code
            rec["coverage_state"]="SOURCE_ACCESS_BLOCKED_STOP_NO_RETRY" if e.code in (403,429) else "SOURCE_HTTP_NON200_UNVERIFIED"
            if e.code in (403,429):halt=True
        except (ValueError,TimeoutError,OSError) as e:
            rec["coverage_state"]="SOURCE_UNAVAILABLE_UNVERIFIED"
            rec["error_kind"]=type(e).__name__
        records.append(rec)
        if not halt:
            pause(1.2)
    manifest={
        "schema":SCHEMA,"source_limited_OGD_dataset_ids":[x["dataset_id"] for x in SOURCES],
        "dataset_licenses_only_NOT_entire_exchange_content":True,
        "official_open_data_license":DATASET_LICENSE,"license_url":LICENSE_URL,
        "source_attribution_required":True,
        "source_retrieved_utc":acquired_utc,"max_possible_source_GETs":2,
        "per_source_coverage":records,
        "true_2006_2025_dated_open_closed_venue_calendar_CERTIFIED":False,
        "true_2006_2025_TWSE_TPEX_PIT_ordinary_issuer_days_CERTIFIED":False,
        "actual_Tplus1_orderbook_fill_and_aftercost_OOS_proven":False,
        "no_other_TWSE_TPEX_or_provider_endpoint_accessed":True,
        "no_original_16_code_2232_red2x_signal_selection_modified":True,
        "original_finmind_free_source_remains_private_noncommercial":True,
    }
    (root/"manifest.json").write_bytes(canon(manifest))
    (root/"quality_gate.json").write_bytes(canon({
        "status":"STOP_REVIEW_REQUIRED",
        "reason":"INDEX_DATES_ARE_NOT_A_COMPLETE_OPEN_CLOSED_VENUE_SESSION_CALENDAR",
        "attribution_and_source_licenses_documented":True,
        "no_dates_inferred_open_or_closed_from_absence":True,
        "no_2006_2025_full_market_PIT_strategy_aftercost_claim":True,
    }))
    return manifest

def verify(root:Path)->dict:
    m=json.loads((root/"manifest.json").read_bytes())
    if (m["schema"]!=SCHEMA or m["source_limited_OGD_dataset_ids"]!=
        [s["dataset_id"] for s in SOURCES] or len(m["per_source_coverage"])!=len(SOURCES)
        or m["max_possible_source_GETs"]!=2):
        raise ValueError("Unexpected original official source scope/manifest")
    outcomes={}
    for src,rec in zip(SOURCES,m["per_source_coverage"]):
        if (rec["dataset_id"]!=src["dataset_id"] or
            rec["dataset_page"]!=src["dataset_page"] or
            rec["original_resource_url"]!=src["resource"] or
            rec["source_specific_license"]!=DATASET_LICENSE):
            raise ValueError("Original government source attribution or URL changed")
        path=rec["original_source_path"]
        if path:
            f=root/path
            if f.is_symlink() or not f.is_file():
                raise ValueError("Immutable original source file absent")
            body=f.read_bytes()
            if sha(body)!=rec["original_sha256"] or len(body)!=rec["original_bytes"]:
                raise ValueError("Original source SHA/size did not replay")
            if rec["coverage_state"]=="PARSED_ORIGINAL_INDEX_DATED_OBSERVATIONS_ONLY":
                if coverage(body,src)!=rec["coverage"]:
                    raise ValueError("Original official index coverage parsing changed")
            elif rec["coverage_state"]!="SOURCE_FORMAT_UNVERIFIED":
                raise ValueError("Unexpected source bytes without evidence classification")
        else:
            if rec["coverage"] is not None:
                raise ValueError("Source missing yet claimed date coverage")
        outcomes[src["venue"]]={"state":rec["coverage_state"],
            "observed_years":list(rec["coverage"]["observed_source_year_counts"]) if rec["coverage"] else [],
            "original_source_sha256_verified":bool(path)}
    if json.loads((root/"quality_gate.json").read_bytes())["status"]!="STOP_REVIEW_REQUIRED":
        raise ValueError("Full historic PIT quality gate was improperly promoted")
    return {"status":"STOP_REVIEW_REQUIRED","original_source_checks":outcomes,
            "no_additional_HTTP_GETs_during_independent_verification":True}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        print(json.dumps(verify(a.out),ensure_ascii=False,sort_keys=True));return
    m=build(a.out)
    print(json.dumps({"status":"STOP_REVIEW_REQUIRED","sources":[{
        "venue":r["venue"],"dataset":r["dataset_id"],"state":r["coverage_state"],
        "actual_index_rows":r["coverage"]["raw_index_row_count"] if r["coverage"] else None,
        "first":r["coverage"]["first_observed_index_day"] if r["coverage"] else None,
        "last":r["coverage"]["last_observed_index_day"] if r["coverage"] else None,
        "historic_years_with_index_rows":r["coverage"]["historic_years_2006_2025_with_at_least_one_index_row"] if r["coverage"] else None,
    } for r in m["per_source_coverage"]]},ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    main()
