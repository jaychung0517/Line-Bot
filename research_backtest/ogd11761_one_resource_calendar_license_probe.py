"""Single officially government-open-data-licensed TWSE holiday CSV resource audit.

This is NOT a historical market calendar, OPEN/closed session membership file,
or an independently verified T+1 fill. Licensed resource is specifically the
single source file linked from https://data.gov.tw/dataset/11761 . The official
dataset currently describes the LATEST annual release, not a 2006–2025 set.

Exactly ONE bounded HTTPS request for the corresponding official resource.
Never crawl unlicensed alternative TWSE or TPEx endpoints, URLs, years or
securities. The independent job NEVER makes a second HTTP request.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

DATASET_PAGE = "https://data.gov.tw/dataset/11761"
LICENSE_PAGE = "https://data.gov.tw/license"
DATASET_ID = "11761"
SOURCE_URL = "https://www.twse.com.tw/holidaySchedule/holidaySchedule?response=open_data"
MAX_BYTES = 150_000
ORIGINAL = "original_official_open_data/twse_open_close_dates_latest.csv"
SCHEMA = "TWSE_OGD11761_ONE_LICENSED_RESOURCE_COVERAGE_CHECK_NOT_HISTORY"
HEADER_ALIASES = {
    "name":("名稱","Name","name"),
    "date":("日期","Date","date"),
    "weekday":("星期","Weekday","weekday"),
    "description":("說明","Description","description"),
}

def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def canon(record) -> bytes:
    return (json.dumps(record,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf-8")

def _date(value: str) -> str:
    """ROC year, not ISO YYYY; never confuse annual 115 with 2015."""
    clean=value.strip()
    m=re.fullmatch(r"([0-9]{2,3})[/\-]?([0-9]{2})[/\-]?([0-9]{2})",clean)
    if m is None:
        raise ValueError("Unexpected official ROC stock exchange calendar date representation")
    y=int(m.group(1))+1911
    d=date(y,int(m.group(2)),int(m.group(3)))
    if not (2000<=y<=2100):
        raise ValueError("Official calendar outside licensed audit guard years")
    return d.isoformat()

def _head(rows: list[list[str]]) -> tuple[int,dict[str,int]]:
    """Only explicitly named columns; never silently guess shifted fields."""
    for i,row in enumerate(rows[:4]):
        mapping={}
        for tag,names in HEADER_ALIASES.items():
            found=[j for j,field in enumerate(row) if field.strip().lstrip("\ufeff") in names]
            if len(found)==1:
                mapping[tag]=found[0]
        if set(mapping)==set(HEADER_ALIASES) and len(set(mapping.values()))==4:
            return i,mapping
    raise ValueError("Licensed holiday CSV resource schema missing or changed")

def interpret(raw: bytes) -> dict:
    if not raw or len(raw)>MAX_BYTES:
        raise ValueError("Missing/excessive official licensed annual calendar bytes")
    try:
        content=raw.decode("utf-8-sig")
    except UnicodeError as e:
        raise ValueError("Official licensed CSV not valid UTF8; DO NOT guess encoding") from e
    if "<html" in content.lower()[:600]:
        raise ValueError("Official holiday data returned HTML rather than CSV")
    reader=csv.reader(io.StringIO(content,newline=""))
    rows=list(reader)
    start,fields=_head(rows)
    parsed=[]
    for row in rows[start+1:]:
        if not row or all(not s.strip() for s in row):
            continue
        if len(row)<=max(fields.values()):
            raise ValueError("Official holiday CSV unexpected missing columns")
        vals={k:row[idx].strip() for k,idx in fields.items()}
        day=_date(vals["date"])
        if not vals["name"]:
            raise ValueError("Official holiday CSV missing description/name")
        # These are event ANNOUNCEMENTS, not full date/open session records.
        # Every trading day NOT LISTED is still UNKNOWN until independent
        # historical open/closed session completeness is documented.
        if "市場無交易" in vals["name"]:
            category="EXPLICIT_MARKET_NO_TRADING_ANNOUNCEMENT"
        elif "開始交易日" in vals["name"]:
            category="EXPLICIT_TRADING_START_ANNOUNCEMENT"
        elif "最後交易日" in vals["name"]:
            category="LAST_TRADING_DAY_ANNOUNCEMENT_NOT_NEXT_DAY_PROOF"
        else:
            category="SCHEDULE_NOTICE_DO_NOT_ASSUME_NEXT_SESSION"
        parsed.append((day,category,vals))
    if not parsed:
        raise ValueError("Official annual holiday CSV has no dated rows")
    dates=[r[0] for r in parsed]
    if len(set(dates))!=len(dates):
        raise ValueError("Duplicate date in annual market schedule")
    years=sorted({int(s[:4]) for s in dates})
    cnt=dict(sorted(Counter(x[1] for x in parsed).items()))
    return {
        "original_CSV_rows":len(parsed),
        "calendar_years":years,
        "observed_date_min":min(dates),
        "observed_date_max":max(dates),
        "notice_categories":cnt,
        "only_announcement_rows_not_all_venue_trading_sessions":True,
        "does_not_verify_any_historical_2006_2025_market_day":not any(2006<=y<=2025 for y in years),
        "source_has_complete_2006_2025_TWSE_trading_sessions":False,
        "source_has_complete_2006_2025_TPEX_trading_sessions":False,
        "issuer_ordinary_share_PIT_universe_coverage":False,
        "publication_at_historical_T_close_verified":False,
        "quote_open_or_execution_fill_verified":False,
    }

def _request(getter=None) -> tuple[int,bytes]:
    if getter is not None:
        return getter(SOURCE_URL)
    req=urllib.request.Request(SOURCE_URL,headers={
        "Accept":"text/csv",
        "User-Agent":"OGD11761-single-public-open-data-resource-audit/1.0",
    })
    with urllib.request.urlopen(req,timeout=20) as resp:
        url=urllib.parse.urlsplit(resp.geturl())
        if url.scheme!="https" or url.hostname not in ("www.twse.com.tw","wwwc.twse.com.tw"):
            raise ValueError("Unexpected redirect outside EXACT official TWSE data resource")
        if url.path!="/holidaySchedule/holidaySchedule":
            raise ValueError("Official CSV resource path changed")
        return resp.status,resp.read(MAX_BYTES+1)

def create(out: Path, *, getter=None, fetched_utc: str|None=None) -> dict:
    if out.exists():
        raise ValueError("Never overwrite immutable annual official resource source")
    out.mkdir(parents=True,exist_ok=False)
    attempts=0
    try:
        attempts+=1
        code,raw=_request(getter)
        if code in (403,429):
            raise ValueError("Official access 403/429: DO NOT retry or circumvent")
        if code!=200:
            raise ValueError("Official open government CSV non-200 response")
        measured=interpret(raw)
        path=out/ORIGINAL
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(raw)
        if fetched_utc is None:
            fetched_utc=datetime.now(timezone.utc).isoformat()
        if datetime.fromisoformat(fetched_utc).tzinfo is None:
            raise ValueError("Source acquisition UTC timezone missing")
        manifest={
            "schema":SCHEMA,
            "publisher":"Financial Supervisory Commission Securities and Futures Bureau / TWSE",
            "dataset_id":DATASET_ID,"license":"Open Government Data License 1.0",
            "dataset_page":DATASET_PAGE,"license_clause_url":LICENSE_PAGE,
            "exact_resource_url":SOURCE_URL,"source_fetched_utc":fetched_utc,
            "request_count":attempts,"source_http":code,
            "original_resource_member":ORIGINAL,"raw_bytes":len(raw),
            "raw_sha256":digest(raw),"audit":measured,
            "source_specific_government_dataset_license_documented":True,
            "attribution_required":True,
            "not_permission_for_other_TWSE_TPEX_licensable_feeds":True,
            "no_more_than_ONE_request":True,
            "marketwide_historic_2006_2025_quality_ACCEPTED":False,
        }
        (out/"manifest.json").write_bytes(canon(manifest))
        (out/"quality_gate.json").write_bytes(canon({
            "status":"STOP_REVIEW_REQUIRED",
            "dataset_specific_license_evidence":"DOCUMENTED",
            "historic_2006_2025_full_venue_calendar":"NOT_VERIFIED",
            "issuer_PIT_membership":"NOT_VERIFIED",
            "actual_Tplus1_Tplus3_Tplus5_real_fill":"NOT_VERIFIED",
            "original_16_code_study_signals_untouched":True,
            "errors":[],
        }))
        return manifest
    except Exception as e:
        # Preserve the failure reason, never guess missing annual data is a holiday.
        (out/"source_error.json").write_bytes(canon({
            "status":"STOP_ERROR","error_type":type(e).__name__,
            "error":str(e)[:300],"attempts":attempts,
            "no_unlicensed_retry":True,
        }))
        raise

def verify(out:Path) -> dict:
    path=out/ORIGINAL
    if not path.is_file() or path.is_symlink():
        raise ValueError("Original official licensed source bytes are missing")
    raw=path.read_bytes()
    m=json.loads((out/"manifest.json").read_bytes())
    if (m.get("schema")!=SCHEMA or m.get("dataset_id")!=DATASET_ID
        or m.get("exact_resource_url")!=SOURCE_URL
        or m.get("dataset_page")!=DATASET_PAGE
        or m.get("license_clause_url")!=LICENSE_PAGE
        or m.get("request_count")!=1 or m.get("source_http")!=200
        or digest(raw)!=m.get("raw_sha256") or len(raw)!=m.get("raw_bytes")
        or interpret(raw)!=m.get("audit")):
        raise ValueError("Independent source bytes+license URL+coverage classification changed")
    expected={
        "status":"STOP_REVIEW_REQUIRED",
        "dataset_specific_license_evidence":"DOCUMENTED",
        "historic_2006_2025_full_venue_calendar":"NOT_VERIFIED",
        "issuer_PIT_membership":"NOT_VERIFIED",
        "actual_Tplus1_Tplus3_Tplus5_real_fill":"NOT_VERIFIED",
        "original_16_code_study_signals_untouched":True,"errors":[],
    }
    if (out/"quality_gate.json").read_bytes()!=canon(expected):
        raise ValueError("Historic session fail-closed quality gate was altered")
    return {"status":"STOP_REVIEW_REQUIRED",
            "original_public_csv_SHA256_verified":True,
            "date_schema_and_scope_reparsed":True,
            "licensed_data_has_complete_historic_market_calendar":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        print(json.dumps(verify(a.out),sort_keys=True))
        return
    m=create(a.out)
    print(json.dumps({
        "status":"STOP_REVIEW_REQUIRED",
        "original_source_rows":m["audit"]["original_CSV_rows"],
        "source_years":m["audit"]["calendar_years"],
        "no_full_2006_2025_market_calendar":True,
        "source_license":"OGD1.0",
        "original_SHA256":m["raw_sha256"],
    },ensure_ascii=False,sort_keys=True))

if __name__=="__main__":
    main()
