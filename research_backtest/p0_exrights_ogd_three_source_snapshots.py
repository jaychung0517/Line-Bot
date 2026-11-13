"""P0 bounded, source-license-specific TWSE/TPEx EX-RIGHTS original snapshots.

One public OGD-v1-licensed official GET for each distinct dataset #89748,
#11633, #11634; NO historical backfill, trading, paid feeds or credentials.
Actual ex-rights scheduled dates and source snapshot publication time differ:
these are raw retrospective/preview evidence, NOT paid/executed entitlements.
"""
from __future__ import annotations

import argparse
from datetime import date,datetime,timezone
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import urllib.error
import urllib.request

SCHEMA="P0_OGD89748_11633_11634_EXRIGHTS_ORIGINAL_LATEST_SOURCE_V1"
LICENSE_NAME="政府資料開放授權條款－第1版"
LICENSE_URL="https://data.gov.tw/license"
MAX_BYTES=8*1024*1024
MAX_ROWS=30000
SOURCES=(
    {
        "market":"TWSE", "purpose":"EX_RIGHTS_PREVIEW_NOT_REALIZED",
        "dataset_id":"89748",
        "portal":"https://data.gov.tw/dataset/89748",
        "url":"https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL",
        "filename":"original_twse_ogd89748_exrights_preview.json",
    },
    {
        "market":"TPEX", "purpose":"EX_RIGHTS_REFERENCE_PRICE_NEXT_SESSION_ONLY",
        "dataset_id":"11633",
        "portal":"https://data.gov.tw/dataset/11633",
        "url":"https://www.tpex.org.tw/openapi/v1/tpex_exright_daily",
        "filename":"original_tpex_ogd11633_next_day_reference.json",
    },
    {
        "market":"TPEX", "purpose":"EX_RIGHTS_PREVIEW_NOT_REALIZED",
        "dataset_id":"11634",
        "portal":"https://data.gov.tw/dataset/11634",
        "url":"https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost",
        "filename":"original_tpex_ogd11634_exrights_preview.json",
    },
)
META_FIELDS=("market","purpose","dataset_id","original_source_sha256",
             "original_source_bytes","source_state","records",
             "field_names_json","source_date_key","source_code_key",
             "parsed_calendar_event_date_min","parsed_calendar_event_date_max",
             "event_date_parsed_count","event_date_invalid_count",
             "distinct_source_code_strings",
             "earliest_knowledge_at_event_date_verified",
             "economic_ex_dividend_payment_verified",
             "issuer_PIT_ordinary_verified")
DATE_CANDIDATES=("Date","ExRightDate","ExDividendDate","除權息日期","除權日期","除息日期")
CODE_CANDIDATES=("Code","股票代號","代號","SecuritiesCompanyCode","StockCode")


def canonical(obj):
    return (json.dumps(obj,ensure_ascii=False,sort_keys=True,
                       separators=(",",":"))+"\n").encode("utf-8")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def parse_source_day(value):
    s=str(value or "").strip()
    # Compact ROC YYYYMMM and Gregorian YYYYMMDD need UNAMBIGUOUS
    # fixed digit splits; greedy \d{3,4} would misparse 1151116.
    if re.fullmatch(r"\d{7}",s):
        yy,mm,dd=int(s[:3]),int(s[3:5]),int(s[5:7])
    elif re.fullmatch(r"\d{8}",s):
        yy,mm,dd=int(s[:4]),int(s[4:6]),int(s[6:8])
    else:
        match=re.fullmatch(r"(\d{3,4})[/.-](\d{1,2})[/.-](\d{1,2})",s)
        if not match:
            return None
        yy,mm,dd=(int(x) for x in match.groups())
    if yy<1911: yy+=1911
    try:
        out=date(yy,mm,dd)
    except ValueError:
        return None
    return out.isoformat() if 1980<=yy<=2100 else None


def record_inventory(raw,spec):
    if not isinstance(raw,bytes) or not raw or len(raw)>MAX_BYTES or raw.lstrip()[:1]!=b"[":
        raise ValueError("Official OGD source invalid JSON array/HTML/oversize")
    rows=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(rows,list) or len(rows)>MAX_ROWS:
        raise ValueError("Official source source record count implausibly large")
    if any(not isinstance(item,dict) for item in rows):
        raise ValueError("Official source contains non-object record")
    names=sorted({str(k) for item in rows for k in item})
    date_field=next((k for k in DATE_CANDIDATES if k in names),None)
    code_field=next((k for k in CODE_CANDIDATES if k in names),None)
    parsed=[]
    invalid=0
    codes=set()
    for item in rows:
        if date_field is not None:
            candidate=str(item.get(date_field,"")).strip()
            if candidate not in ("","-","--","null"):
                dt=parse_source_day(candidate)
                if dt is None:
                    invalid+=1
                else:
                    parsed.append(dt)
        if code_field and str(item.get(code_field,"")).strip():
            codes.add(str(item[code_field]).strip())
    # Source business event date is NOT a known-at-time stock data timestamp.
    # Mixed row/field formats are preserved unmodified for manual source audit.
    return {
        "records":len(rows),
        "field_names":names,
        "source_date_key":date_field,
        "source_code_key":code_field,
        "parsed_calendar_event_date_min":min(parsed) if parsed else None,
        "parsed_calendar_event_date_max":max(parsed) if parsed else None,
        "event_date_parsed_count":len(parsed),
        "event_date_invalid_count":invalid,
        "distinct_source_code_strings":len(codes),
        "empty_snapshot_not_evidence_of_missing_historical_events":len(rows)==0,
        "data_is_source_event_preview_or_next_day_reference_only":True,
        "individual_historical_stock_cash_receipt_proven":False,
        "historic_company_entitlement_announcement_asof_T_proven":False,
    }


def one_public_get(spec,*,opener=urllib.request.urlopen):
    req=urllib.request.Request(spec["url"],headers={
        "User-Agent":"TWVolumeP0OGDV1ThreeLicensedEXRightSources/1.0",
        "Accept":"application/json",
    })
    with opener(req,timeout=23) as r:
        target=r.geturl() if hasattr(r,"geturl") else spec["url"]
        if target!=spec["url"]:
            raise ValueError("Redirect away from exact separately-licensed official API")
        raw=r.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("Official OGD body larger than bounded source maximum")
    return raw


def inventory_csv(entries):
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=META_FIELDS,lineterminator="\n")
    writer.writeheader()
    for e in entries:
        summary=e.get("summary",{})
        writer.writerow({
            "market":e["market"],"purpose":e["purpose"],
            "dataset_id":e["dataset_id"],
            "original_source_sha256":e.get("raw_sha256",""),
            "original_source_bytes":e.get("raw_bytes",""),
            "source_state":e["source_state"],
            "records":summary.get("records",""),
            "field_names_json":json.dumps(summary.get("field_names",[]),ensure_ascii=False),
            "source_date_key":summary.get("source_date_key",""),
            "source_code_key":summary.get("source_code_key",""),
            "parsed_calendar_event_date_min":summary.get("parsed_calendar_event_date_min",""),
            "parsed_calendar_event_date_max":summary.get("parsed_calendar_event_date_max",""),
            "event_date_parsed_count":summary.get("event_date_parsed_count",""),
            "event_date_invalid_count":summary.get("event_date_invalid_count",""),
            "distinct_source_code_strings":summary.get("distinct_source_code_strings",""),
            "earliest_knowledge_at_event_date_verified":False,
            "economic_ex_dividend_payment_verified":False,
            "issuer_PIT_ordinary_verified":False,
        })
    return stream.getvalue().encode("utf-8")


def gate_for(entries):
    return {
        "status":"STOP_REVIEW_REQUIRED",
        "official_individually_licensed_original_sources_observed":sum(
            e["source_state"] in ("SOURCE_STRUCTURE_OBSERVED",
                                  "EMPTY_SOURCE_OBSERVED_NOT_HISTORIC_ZERO")
            for e in entries),
        "source_access_or_schema_error_count":sum(
            e["source_state"] not in ("SOURCE_STRUCTURE_OBSERVED",
                                      "EMPTY_SOURCE_OBSERVED_NOT_HISTORIC_ZERO")
            for e in entries),
        "preview_dates_are_NOT_historical_known_at_PIT":True,
        "listed_exrights_2006_2026_complete":"NOT_VERIFIED",
        "OTC_exrights_2006_2026_complete":"NOT_VERIFIED",
        "cash_payment_stock_rights_record_dates":"NOT_VERIFIED",
        "capital_reduction_mergers_and_issuer_code_reuse":"NOT_VERIFIED",
        "full_market_500bar_daily_OHLCV_and_delisted":"NOT_VERIFIED",
        "V12_after_cost_realized_R_swing_profit":"NOT_COMPUTED",
    }


def gather(out:Path,*,fetch=one_public_get,clock=None):
    out.mkdir(parents=True,exist_ok=False)
    timestamp=(clock or datetime.now(timezone.utc)).isoformat()
    manifest={
        "schema":SCHEMA,
        "retrieved_at_utc":timestamp,
        "exact_requests_per_source":1,
        "dataset_specific_OGD_v1_license":LICENSE_NAME,
        "license_url":LICENSE_URL,
        "no_paid_historical_market_vendor_or_API_secrets_used":True,
        "source_snapshot_versions_not_historical_PIT":True,
        "sources":[],
    }
    for spec in SOURCES:
        e={key:spec[key] for key in ("market","purpose","dataset_id","portal","url","filename")}
        e["license"]=LICENSE_NAME
        try:
            raw=fetch(spec)
            if not isinstance(raw,bytes) or not raw or len(raw)>MAX_BYTES:
                raise ValueError("Source empty/invalid/unbounded response")
            (out/spec["filename"]).write_bytes(raw)
            e["raw_sha256"]=sha(raw)
            e["raw_bytes"]=len(raw)
            try:
                e["summary"]=record_inventory(raw,spec)
                e["source_state"]=(
                    "SOURCE_STRUCTURE_OBSERVED" if e["summary"]["records"]
                    else "EMPTY_SOURCE_OBSERVED_NOT_HISTORIC_ZERO"
                )
            except (ValueError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
                e["source_state"]="SOURCE_SCHEMA_UNVERIFIED"
                e["error_type"]=type(exc).__name__
                e["error_excerpt"]=str(exc)[:135]
        except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,
                OSError,ValueError,TypeError) as exc:
            e["source_state"]="SOURCE_ACCESS_UNAVAILABLE"
            e["error_type"]=type(exc).__name__
            e["http_status"]=getattr(exc,"code",None)
        manifest["sources"].append(e)
    report=inventory_csv(manifest["sources"])
    (out/"inventory.csv").write_bytes(report)
    manifest["inventory_csv_sha256"]=sha(report)
    manifest["inventory_csv_bytes"]=len(report)
    (out/"manifest.json").write_bytes(canonical(manifest))
    (out/"quality_gate.json").write_bytes(canonical(gate_for(manifest["sources"])))
    return manifest,gate_for(manifest["sources"])


def replay(out:Path):
    m=json.loads((out/"manifest.json").read_bytes())
    g=json.loads((out/"quality_gate.json").read_bytes())
    if (m.get("schema")!=SCHEMA
        or m.get("dataset_specific_OGD_v1_license")!=LICENSE_NAME
        or m.get("license_url")!=LICENSE_URL
        or m.get("exact_requests_per_source")!=1
        or len(m.get("sources",[]))!=len(SOURCES)
        or gate_for(m["sources"])!=g):
        raise ValueError("OGD license, source inventory or fail-closed gate invalid")
    for expected,item in zip(SOURCES,m["sources"]):
        for name in ("market","purpose","dataset_id","portal","url","filename"):
            if item.get(name)!=expected[name]:
                raise ValueError("Original source identity/rights changed")
        p=out/expected["filename"]
        has_original=item.get("raw_sha256") is not None
        if has_original:
            if not p.is_file() or p.is_symlink():
                raise ValueError("Missing original government source bytes")
            raw=p.read_bytes()
            if sha(raw)!=item["raw_sha256"] or len(raw)!=item["raw_bytes"]:
                raise ValueError("Original source SHA/size mismatch")
            if item["source_state"] in ("SOURCE_STRUCTURE_OBSERVED",
                                        "EMPTY_SOURCE_OBSERVED_NOT_HISTORIC_ZERO"):
                if record_inventory(raw,expected)!=item["summary"]:
                    raise ValueError("Independent exact source-event inventory differs")
        elif p.exists():
            raise ValueError("Original bytes with manifest claiming absent source")
    b=inventory_csv(m["sources"])
    p=out/"inventory.csv"
    if (p.is_symlink() or p.read_bytes()!=b
        or sha(b)!=m["inventory_csv_sha256"]
        or len(b)!=m["inventory_csv_bytes"]):
        raise ValueError("Source specific derived inventory differs")
    extra={p.name for p in out.iterdir()}-{
        "inventory.csv","quality_gate.json","manifest.json",
        *(s["filename"] for s in SOURCES)
    }
    if extra:
        raise ValueError("Unexpected extra raw historical market original file")
    return {"source_states":{x["dataset_id"]:x["source_state"] for x in m["sources"]},
            "source_counts":{x["dataset_id"]:x.get("summary",{}).get("records") for x in m["sources"]},
            "original_source_SHA_and_rederived_inventory_verified":True,
            "full_company_action_PIT_R_completeness":False,
            "quality":"STOP_REVIEW_REQUIRED"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    opts=p.parse_args()
    result=replay(opts.out) if opts.verify else gather(opts.out)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
