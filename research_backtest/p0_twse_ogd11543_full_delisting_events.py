"""P0 source: one exact TWSE official OGD-v1 #11543 delisting history.

The source supplies retrospective delisting EVENT dates and code strings, not
PIT-known issuer-day ordinary-share membership, and not historical OHLCV.
No broad TWSE crawling, paid source URLs, API keys, trades or source rehosting.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timezone
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import urllib.error
import urllib.request

SOURCE = "https://openapi.twse.com.tw/v1/company/suspendListingCsvAndHtml"
PORTAL = "https://data.gov.tw/dataset/11543"
LICENSE = "https://data.gov.tw/license"
LICENSE_NAME = "政府資料開放授權條款－第1版"
SCHEMA = "P0_TWSE_OGD11543_HISTORIC_DELISTING_EVENT_REGISTER_V1"
ORIGINAL = "original_OGD11543_twse_delisted.json"
DERIVED = "twse_expost_delisting_events.csv"
MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 12000
MIN_HISTORICAL_ROWS = 100
FIELDS = (
    "venue", "source_code", "source_company_name",
    "reported_termination_date", "original_source_sha256",
    "historical_ordinary_share_verified",
    "original_known_at_for_historic_signal",
    "issuer_identity_code_reuse_reconciled",
)


def canonical(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,
                       separators=(",",":"))+"\n").encode("utf-8")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def event_date(value):
    text=str(value).strip()
    match=re.fullmatch(r"(\d{2,4})[/-](\d{1,2})[/-](\d{1,2})",text)
    if not match:
        raise ValueError("Historical TWSE delisting source date not YYYY/ROC")
    y,m,d=(int(v) for v in match.groups())
    year=y+1911 if y<1911 else y
    day=date(year,m,d)
    if not 1960<=year<=2100:
        raise ValueError("Historical issuer termination date outside source guard")
    return day.isoformat()


def parse(original:bytes):
    if (not original or len(original)>MAX_BYTES or
        original.lstrip()[:1] != b"["):
        raise ValueError("Government OGD11543 source empty/HTML/not exact array")
    rows=json.loads(original.decode("utf-8-sig"))
    if not isinstance(rows,list) or not MIN_HISTORICAL_ROWS<=len(rows)<=MAX_ROWS:
        raise ValueError("Historical delisting list empty or above authorized size")
    out=[]
    identity=set()
    codes=Counter()
    years=Counter()
    for item in rows:
        if not isinstance(item,dict) or set(item)!={"Code","Company","DelistingDate"}:
            raise ValueError("Official #11543 source fields changed; refuse guesses")
        code=str(item["Code"]).strip()
        name=str(item["Company"]).strip()
        if not re.fullmatch(r"[0-9]{4,6}",code) or not name:
            raise ValueError("Official source code/name empty or malformed")
        day=event_date(item["DelistingDate"])
        key=(code,day,name)
        if key in identity:
            raise ValueError("Exact duplicate original termination event")
        identity.add(key)
        codes[code]+=1
        years[day[:4]]+=1
        out.append({
            "venue":"TWSE",
            "source_code":code,
            "source_company_name":name,
            "reported_termination_date":day,
            "original_source_sha256":sha(original),
            "historical_ordinary_share_verified":False,
            "original_known_at_for_historic_signal":False,
            "issuer_identity_code_reuse_reconciled":False,
        })
    out.sort(key=lambda r:(r["reported_termination_date"],r["source_code"],
                           r["source_company_name"]))
    if (out[0]["reported_termination_date"]>"2008-12-31" or
        out[-1]["reported_termination_date"]<"2024-01-01"):
        raise ValueError("OGD11543 latest source does not span required historical eras")
    summary={
        "raw_source_record_count":len(rows),
        "normalized_source_event_count":len(out),
        "distinct_code_strings":len(codes),
        "code_strings_with_multiple_observed_events":sum(n>1 for n in codes.values()),
        "source_date_oldest":out[0]["reported_termination_date"],
        "source_date_latest":out[-1]["reported_termination_date"],
        "year_counts":dict(sorted(years.items())),
        "source_expost_events_dated_2006_through_2026":sum(
            "2006-01-01"<=r["reported_termination_date"]<="2026-12-31" for r in out
        ),
        "all_20y_delisted_ordinary_equity_universe_complete":False,
        "tpex_delisted_issuer_coverage":False,
        "every_historic_source_date_was_public_at_its_trading_day":False,
        "listed_until_effective_delist_proven":False,
        "historical_issuer_code_reuse_crosswalk_completed":False,
        "original_source_delisted_issuers_missing_ohlcv":True,
    }
    return out,summary


def csv_data(rows):
    f=io.StringIO(newline="")
    writer=csv.DictWriter(f,fieldnames=FIELDS,lineterminator="\n")
    writer.writeheader()
    for r in rows:
        if set(r)!=set(FIELDS):
            raise ValueError("Unreviewed original source-derived field")
        writer.writerow(r)
    return f.getvalue().encode("utf-8")


def read_once(*, opener=urllib.request.urlopen):
    req=urllib.request.Request(SOURCE,headers={
        "Accept":"application/json",
        "User-Agent":"TWVolumeP0OGDL11543HistoricallyDelistedIssuerEvents/1.0",
    })
    with opener(req,timeout=24) as resp:
        real=resp.geturl() if hasattr(resp,"geturl") else SOURCE
        if real!=SOURCE:
            raise ValueError("Official licensed TWSE source URL redirected")
        status=resp.status if hasattr(resp,"status") else 200
        if status!=200:
            raise ValueError("OGD11543 official source HTTP non-200")
        raw=resp.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("OGD11543 source exceeds 4MiB")
    return raw


def make(out:Path, *, getter=read_once, utc=None):
    out.mkdir(parents=True,exist_ok=False)
    acquired=(utc or datetime.now(timezone.utc)).isoformat()
    if datetime.fromisoformat(acquired).utcoffset() is None:
        raise ValueError("Source retrieval time must be timezone aware")
    record={
        "schema":SCHEMA,
        "official_source":SOURCE,
        "government_dataset":PORTAL,
        "dataset_specific_license":LICENSE_NAME,
        "license_url":LICENSE,
        "retrieved_at_utc":acquired,
        "single_official_public_request":True,
        "original_file":ORIGINAL,
        "source_status":"NOT_OBSERVED",
        "normalized_status":"NOT_OBSERVED",
        "historical_delisted_PIT_security_master_completed":False,
        "TWSE_TPEX_full_market_2006_2026_issuer_history_proven":False,
        "no_historical_vendor_or_paid_price_feed_used":True,
    }
    try:
        raw=getter()
        if not isinstance(raw,bytes) or not raw or len(raw)>MAX_BYTES:
            raise ValueError("OGD11543 public source empty or oversize")
        (out/ORIGINAL).write_bytes(raw)
        record["raw_source_sha256"]=sha(raw)
        record["raw_source_bytes"]=len(raw)
        try:
            rows,summary=parse(raw)
            der=csv_data(rows)
            (out/DERIVED).write_bytes(der)
            record.update(source_status="VALID_OBSERVED_HISTORIC_EVENTS",
                          normalized_status="EX_POST_SOURCE_EVENT_LEDGER",
                          derived_csv_sha256=sha(der),
                          derived_csv_bytes=len(der),
                          source_summary=summary)
        except (ValueError,UnicodeError,TypeError,KeyError,json.JSONDecodeError) as e:
            record.update(source_status="SOURCE_SCHEMA_UNVERIFIED",
                          normalized_status="NOT_ADMITTED",
                          validation_error=type(e).__name__+": "+str(e)[:160])
    except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,
            OSError,ValueError,TypeError) as e:
        record.update(source_status="SOURCE_ACCESS_UNAVAILABLE",
                      validation_error=type(e).__name__+": "+str(e)[:160])
    (out/"manifest.json").write_bytes(canonical(record))
    (out/"quality_gate.json").write_bytes(canonical({
        "status":"STOP_REVIEW_REQUIRED",
        "licensed_dataset_11543_original_source":
            "VALID" if record["source_status"]=="VALID_OBSERVED_HISTORIC_EVENTS" else "NOT_VERIFIED",
        "delisting_event_dates_retroactively_observed":
            record["source_status"]=="VALID_OBSERVED_HISTORIC_EVENTS",
        "ordinary_share_asof_historic_T":"NOT_VERIFIED",
        "listed_from_first_trade_to_actual_termination_interval":"NOT_VERIFIED",
        "historic_stock_reused_codes_and_MA_500bar":"NOT_VERIFIED",
        "other_market_TPEX_delist_universe":"NOT_VERIFIED",
        "dated_ex_dividend_capital_reduction_entitlements":"NOT_VERIFIED",
        "all_stock_daily_prices_2006_2026":"NOT_VERIFIED",
        "after_cost_dynamic_R_swing_PnL":"NOT_COMPUTED",
    }))
    return record


def verify(out:Path):
    m=json.loads((out/"manifest.json").read_bytes())
    g=json.loads((out/"quality_gate.json").read_bytes())
    if any(m.get(k)!=v for k,v in {
        "schema":SCHEMA,
        "official_source":SOURCE,
        "government_dataset":PORTAL,
        "dataset_specific_license":LICENSE_NAME,
        "license_url":LICENSE,
        "single_official_public_request":True,
        "historical_delisted_PIT_security_master_completed":False,
    }.items()) or g.get("status")!="STOP_REVIEW_REQUIRED":
        raise ValueError("Source identity/license or P0 PIT gate was changed")
    p=out/ORIGINAL
    valid=m.get("source_status")=="VALID_OBSERVED_HISTORIC_EVENTS"
    if p.exists():
        if p.is_symlink():
            raise ValueError("Original source symlink cannot be trusted")
        raw=p.read_bytes()
        if sha(raw)!=m.get("raw_source_sha256") or len(raw)!=m.get("raw_source_bytes"):
            raise ValueError("Original official source SHA/length changed")
        if valid:
            rows,summary=parse(raw)
            der=csv_data(rows)
            derived=out/DERIVED
            if (derived.is_symlink() or not derived.is_file() or
                derived.read_bytes()!=der or sha(der)!=m.get("derived_csv_sha256") or
                len(der)!=m.get("derived_csv_bytes") or
                summary!=m.get("source_summary")):
                raise ValueError("Original event ledger derived CSV/coverage did not replay")
        elif (out/DERIVED).exists():
            raise ValueError("Unverified original source emitted fake delisting rows")
    elif valid or m.get("raw_source_sha256") is not None:
        raise ValueError("Missing admitted original official source bytes")
    if (g.get("licensed_dataset_11543_original_source") !=
            ("VALID" if valid else "NOT_VERIFIED") or
        g.get("ordinary_share_asof_historic_T")!="NOT_VERIFIED" or
        g.get("all_stock_daily_prices_2006_2026")!="NOT_VERIFIED"):
        raise ValueError("Ex-post delisting dates falsely promoted to fully matched PIT prices")
    return {
        "valid_historic_TWSE_delisting_source":valid,
        "original_source_sha_verified":p.exists(),
        "delisting_events":m.get("source_summary",{}).get("normalized_source_event_count"),
        "source_earliest":m.get("source_summary",{}).get("source_date_oldest"),
        "source_latest":m.get("source_summary",{}).get("source_date_latest"),
        "STOP_REVIEW_REQUIRED":True,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    result=verify(args.out) if args.verify else make(args.out)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
