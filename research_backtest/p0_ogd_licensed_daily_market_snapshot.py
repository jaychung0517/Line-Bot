"""P0 bounded licensed government open-data TWSE/TPEx daily all-security snapshots.

ONLY the two explicitly OGD-v1 licensed, published official public daily
snapshot datasets. Not historical backfill, not issuer-day PIT membership,
not ordinary-shares-only, not a substitute for delisted/company actions.
One GET per market per run; no schedule, no provider credentials, no trading.
Do NOT republish as a public market feed; private immutable source+attribution.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

SOURCES = (
    {
        "id": "TWSE", "government_dataset_id": "11549",
        "dataset": "https://data.gov.tw/dataset/11549",
        "publisher": "臺灣證券交易所（政府資料集提供機關：金融監督管理委員會證券期貨局）",
        "url": "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL",
        "file": "licensed_open_snapshot_twse.json",
        "fields": {"date":"Date", "code":"Code", "name":"Name", "open":"OpeningPrice",
                   "high":"HighestPrice","low":"LowestPrice","close":"ClosingPrice",
                   "shares":"TradeVolume","value":"TradeValue"},
    },
    {
        "id": "TPEX", "government_dataset_id": "11370",
        "dataset": "https://data.gov.tw/dataset/11370",
        "publisher": "證券櫃檯買賣中心（政府資料集提供機關：金融監督管理委員會證券期貨局）",
        "url": "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes",
        "file": "licensed_open_snapshot_tpex.json",
        "fields": {"date":"Date", "code":"SecuritiesCompanyCode",
                   "name":"CompanyName","open":"Open","high":"High",
                   "low":"Low","close":"Close","shares":"TradingShares",
                   "value":"TransactionAmount"},
    },
)
PORTAL_LICENSE="https://data.gov.tw/license"
DATASET_SPECIFIC_LICENSE="政府資料開放授權條款－第1版 (OGD 1.0)"
MAX_BYTES=9*1024*1024
MAX_ATTEMPTS=2
RETRY=frozenset((408,429,500,502,503,504,520,521,522,523,524))
EXPECTED_MIN_INSTRUMENTS=100
SCHEMA="P0_OGD_TWSE_TPEX_LATEST_SNAPSHOT_SOURCE_INVENTORY_V1"
FIELDS_REQUIRED=("date","code","name","open","high","low","close","shares","value")


class SnapshotError(Exception):
    def __init__(self, kind, attempts=1, status=None):
        super().__init__(kind)
        self.kind,self.attempts,self.status=kind,attempts,status


def canonical(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode("utf-8")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def roc_day(value):
    val=str(value).strip()
    if re.fullmatch(r"\d{7}",val):
        val=f"{int(val[:3])+1911:04d}-{val[3:5]}-{val[5:]}"
    elif re.fullmatch(r"\d{3}/\d{1,2}/\d{1,2}",val):
        a,b,c=val.split("/")
        val=f"{int(a)+1911:04d}-{int(b):02d}-{int(c):02d}"
    elif re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}",val):
        a,b,c=val.split("/")
        val=f"{int(a):04d}-{int(b):02d}-{int(c):02d}"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",val):
        raise ValueError("Unrecognized original official source date")
    return dt.date.fromisoformat(val).isoformat()


def numeric(text, *, shares=False):
    s=str(text).strip().replace(",","")
    if s in ("","-","--","---","X","N/A","nan","None","null"):
        return None
    v=float(s)
    if not math.isfinite(v) or v<0:
        raise ValueError("Negative, infinite or malformed original source value")
    if shares and not v.is_integer():
        raise ValueError("Noninteger source share volume")
    return int(v) if shares else v


def normalize_market(raw, spec):
    if not raw or len(raw)>MAX_BYTES or raw.lstrip()[:1] in (b"<",):
        raise ValueError("Empty, oversized or HTML market source")
    payload=json.loads(raw.decode("utf-8-sig"))
    if isinstance(payload,dict):
        payload=payload.get("data")
    if not isinstance(payload,list) or len(payload)<EXPECTED_MIN_INSTRUMENTS:
        raise ValueError("Source is not plausible full latest market snapshot")
    fields=spec["fields"]
    seen=set()
    dates=set()
    good_prices=missing_prices=zero_shares=duplicate=0
    bad_codes=0
    examples=[]
    for row in payload:
        if not isinstance(row,dict):
            raise ValueError("Mixed non-records in official daily snapshot")
        if any(k not in row for k in fields.values()):
            # Any schema drift stops the dataset rather than silently counting
            # some instruments as healthy and dropping all others.
            raise ValueError("Official snapshot fields changed")
        day=roc_day(row[fields["date"]])
        dates.add(day)
        code=str(row[fields["code"]]).strip()
        name=str(row[fields["name"]]).strip()
        if not code or not name or len(code)>15:
            bad_codes+=1
            continue
        if (day,code) in seen:
            duplicate+=1
        seen.add((day,code))
        try:
            prices=[numeric(row[fields[k]]) for k in ("open","high","low","close")]
            shares=numeric(row[fields["shares"]],shares=True)
            value=numeric(row[fields["value"]])
            if (any(p is None or p<=0 for p in prices)
                or shares is None or shares==0 or value is None):
                missing_prices+=1
                if shares==0:
                    zero_shares+=1
            elif (prices[1]<max(prices[0],prices[3],prices[2]) or
                  prices[2]>min(prices[0],prices[3],prices[1])):
                raise ValueError("High/low inconsistent with open/close")
            else:
                good_prices+=1
        except (ValueError,TypeError):
            missing_prices+=1
        if len(examples)<3:
            examples.append(code)
    if len(dates)!=1 or duplicate or bad_codes:
        raise ValueError("Mixed snapshot trade dates, duplicate IDs or invalid code/name")
    if not good_prices or good_prices<EXPECTED_MIN_INSTRUMENTS//2:
        raise ValueError("Official source unusably sparse")
    return {
        "source_date":next(iter(dates)),
        "market":spec["id"],
        "all_security_rows":len(payload),
        "unique_source_day_instrument_keys":len(seen),
        "valid_positive_original_price_and_share_rows":good_prices,
        "nonpriced_or_no_trade_source_rows":missing_prices,
        "zero_share_rows_among_nonpriced":zero_shares,
        "first_three_source_codes_for_schema_QA_only":examples,
        "ordinary_share_security_type_PIT_certified":False,
        "historic_delisted_and_market_universe_complete":False,
        "schema_has_required_fields":True,
    }


def get_official(spec, *, opener=urllib.request.urlopen, sleeper=time.sleep):
    req=urllib.request.Request(spec["url"],headers={
        "Accept":"application/json",
        "User-Agent":"TWVolumeP0OGDLicensedDailySnapshot/1.0 (bounded two markets)",
    })
    for attempt in range(1,MAX_ATTEMPTS+1):
        try:
            with opener(req,timeout=22) as response:
                final=response.geturl() if hasattr(response,"geturl") else spec["url"]
                if final!=spec["url"]:
                    raise SnapshotError("source_redirect_not_approved",attempt)
                blob=response.read(MAX_BYTES+1)
            if len(blob)>MAX_BYTES:
                raise SnapshotError("body_exceeds_9MiB",attempt)
            return blob,attempt
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY or attempt>=MAX_ATTEMPTS:
                raise SnapshotError("HTTP_"+str(exc.code),attempt,exc.code) from exc
            sleeper(min(10,2**attempt))
        except (urllib.error.URLError,TimeoutError,ConnectionError) as exc:
            if attempt>=MAX_ATTEMPTS:
                raise SnapshotError("network_unavailable",attempt) from exc
            sleeper(min(10,2**attempt))
    raise RuntimeError("Unreachable")


def result_quality(entries):
    ready=[s for s in entries if s["state"]=="OBSERVED_VALID_SOURCE_SNAPSHOT"]
    dates={s["summary"]["source_date"] for s in ready}
    return {
        "status":"STOP_REVIEW_REQUIRED",
        "two_venue_source_snapshots_observed":len(ready)==2,
        "two_venue_same_source_date":len(ready)==2 and len(dates)==1,
        "research_daily_open_data_ONLY":True,
        "original_licence_per_dataset_OGD_v1_and_attribution_recorded":True,
        "website_and_paid_full_historical_bulk_rights_NOT_VERIFIED":True,
        "point_in_time_ordinary_issuer_day_delisted_history_NOT_VERIFIED":True,
        "company_actions_and_adjusted_economic_cash_flows_NOT_VERIFIED":True,
        "historic_session_official_calendar_NOT_VERIFIED":True,
        "market_regime_2017_to_2026_coverage_NOT_VERIFIED":True,
        "historical_daily_BARS_2006_to_2026_complete":False,
        "patterns_trades_and_realized_R_NOT_COMPUTED":True,
    }


def collect(out:Path, *, downloader=get_official, pause=time.sleep):
    out.mkdir(parents=True,exist_ok=False)
    entries=[]
    for i,spec in enumerate(SOURCES):
        entry={k:spec[k] for k in ("id","government_dataset_id","dataset","publisher","url","file")}
        entry.update({
            "license":DATASET_SPECIFIC_LICENSE,
            "license_url":PORTAL_LICENSE,
            "license_scope":"ONLY this particular official government open-data source",
            "retrieved_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
            "point_in_time_issuer_history":False,
        })
        try:
            raw,attempts=downloader(spec)
            stats=normalize_market(raw,spec)
            (out/spec["file"]).write_bytes(raw)
            entry.update(state="OBSERVED_VALID_SOURCE_SNAPSHOT",attempts=attempts,
                         bytes=len(raw),sha256=digest(raw),summary=stats)
        except SnapshotError as exc:
            entry.update(state="SOURCE_REQUEST_FAILED_NOT_ZERO_BARS",
                         attempts=exc.attempts,error_type=exc.kind,
                         http_status=exc.status)
        except (ValueError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
            entry.update(state="SOURCE_SCHEMA_INVALID_NOT_ZERO_BARS",
                         error_type=type(exc).__name__,
                         error_message=str(exc)[:150])
        entries.append(entry)
        if i+1<len(SOURCES):
            pause(1.5)
    manifest={
        "schema":SCHEMA,
        "source_specification":"Google Drive original research V1.2 / 2026-11-09",
        "source_document":"https://docs.google.com/document/d/1DRd2WksqtcWvkRdrBujs-cnPqXGmklIKaT3l1v3dV4Q/edit",
        "collected_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
        "dataset_specific_license":DATASET_SPECIFIC_LICENSE,
        "license_url":PORTAL_LICENSE,
        "source_attribution":"Financial Supervisory Commission Securities and Futures Bureau, TWSE/TPEx government open datasets #11549 and #11370, OGD v1.0",
        "license_restrictions":"No other provider endpoints may inherit this dataset license",
        "sources":entries,
        "max_external_GET_per_source_per_run":MAX_ATTEMPTS,
        "no_recurring_backfill_or_bulk_provider_crawl":True,
        "no_raw_market_data_in_public_repository":True,
        "source_snapshot_revisions_will_be_preserved_in_private_archive":True,
        "full_time_series_and_PIT_not_proven":True,
    }
    (out/"manifest.json").write_bytes(canonical(manifest))
    gate=result_quality(entries)
    (out/"quality_gate.json").write_bytes(canonical(gate))
    return manifest,gate


def verify(out:Path):
    manifest=json.loads((out/"manifest.json").read_bytes())
    gate=json.loads((out/"quality_gate.json").read_bytes())
    if (manifest.get("schema")!=SCHEMA or
        manifest.get("dataset_specific_license")!=DATASET_SPECIFIC_LICENSE or
        manifest.get("license_url")!=PORTAL_LICENSE or
        manifest.get("max_external_GET_per_source_per_run")!=MAX_ATTEMPTS or
        len(manifest.get("sources",[]))!=len(SOURCES) or
        gate.get("status")!="STOP_REVIEW_REQUIRED" or
        gate!=result_quality(manifest["sources"])):
        raise ValueError("Original metadata, open data license or fail-closed gate changed")
    for original,entry in zip(SOURCES,manifest["sources"]):
        if any(entry.get(key)!=original[key] for key in
               ("id","government_dataset_id","dataset","publisher","url","file")):
            raise ValueError("Source identity/rights metadata was replaced")
        name=original["file"]
        p=out/name
        if entry["state"]=="OBSERVED_VALID_SOURCE_SNAPSHOT":
            if p.is_symlink() or not p.is_file():
                raise ValueError("Source original bytes absent")
            raw=p.read_bytes()
            if len(raw)!=entry["bytes"] or digest(raw)!=entry["sha256"]:
                raise ValueError("Source original byte/size/SHA mismatch")
            if normalize_market(raw,original)!=entry["summary"]:
                raise ValueError("Original OHLCV row/date/QA reconstruction differs")
        elif p.exists():
            raise ValueError("Provider source missing state but original file exists")
        elif entry["state"] not in (
            "SOURCE_REQUEST_FAILED_NOT_ZERO_BARS",
            "SOURCE_SCHEMA_INVALID_NOT_ZERO_BARS"
        ):
            raise ValueError("Unknown original source state")
    return {
        "verified_original_source_sha":True,
        "venues_observed":sum(e["state"]=="OBSERVED_VALID_SOURCE_SNAPSHOT"
                              for e in manifest["sources"]),
        "status":"STOP_REVIEW_REQUIRED",
        "historical_whole_market_PIT_coverage_complete":False,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    opts=p.parse_args()
    if opts.verify:
        print(json.dumps(verify(opts.out),ensure_ascii=False,sort_keys=True))
    else:
        manifest,gate=collect(opts.out)
        print(json.dumps({
            "status":gate["status"],
            "observations":[{
                "market":e["id"],"state":e["state"],
                "trade_date":e.get("summary",{}).get("source_date"),
                "source_rows":e.get("summary",{}).get("all_security_rows"),
                "positive_ohlcv_rows":e.get("summary",{}).get("valid_positive_original_price_and_share_rows"),
                "error":e.get("error_type")
            } for e in manifest["sources"]],
            "two_venue_same_date":gate["two_venue_same_source_date"],
            "longterm_backfilled":False,
        },ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
