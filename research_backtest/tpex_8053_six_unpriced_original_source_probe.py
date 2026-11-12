"""8053 historical TPEx six predeclared nonpriced + positive-volume source checks.

Public official site ONLY, 11 fixed dates/months. Never new FinMind requests.
Private source original 16-code ZIP SHA pinned; preserve original evidence
and stop on 403/429. SOURCE classification is not a trade/fill or PIT claim.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

CODE = "8053"
PRICE_SHA = "5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
SOURCE_DIR = "www.tpex.org.tw"
SOURCE_LIMIT = 1500000
MONTHS = ("2012/10/01","2013/11/01","2014/09/01","2015/09/01","2016/03/01")
SAMPLES = (
    ("2012-10-17",200,356),
    ("2013-11-29",1450,2537),
    ("2014-09-23",924,2180),
    ("2015-09-17",311,482),
    ("2016-03-09",1402,1527),
    ("2016-03-11",50,54),
)
DAYS = tuple(s[0].replace("-","/") for s in SAMPLES)
N_REQUESTS = len(MONTHS)+len(DAYS)
MAX_RESPONSE_BYTES = 1500000
NOT_PROVEN = (
    "issuer_identity_ordinary_shares_PIT_for_every_date",
    "all_historical_8053_issuer_tradeable_status_verified",
    "nonpriced_raw_positive_volume_means_executable_trade",
    "historical_order_fills_salable_deliverable_cashflows_verified",
    "full_market_pit_universe_verified",
    "realized_after_cost_2006_2025_OOS_profitability_proven",
)

def hash_(blob):
    return hashlib.sha256(blob).hexdigest()

def canon(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()

def read_source(source_zip):
    if hash_(source_zip)!=PRICE_SHA:
        raise ValueError("Original private FinMind Free source ZIP SHA changed")
    with zipfile.ZipFile(io.BytesIO(source_zip)) as z:
        if z.testzip() is not None or len(set(z.namelist()))!=len(z.namelist()):
            raise ValueError("Original source archive bad CRC or duplicate entries")
        manifest=json.loads(z.read("manifest.json"))
        if (len(manifest["quality"])!=16
            or manifest["summary"]["red_2x_signal_days_after_500_bars"]!=2232):
            raise ValueError("Original source episode/event denominator drifted")
        x=[q for q in manifest["quality"] if q["stock_id"]==CODE]
        if len(x)!=1: raise ValueError("Original 8053 issuer episode not unique")
        q=x[0]
        if (q["raw_rows"],q["valid_bars"],q["events_red_2x_after_500_bars"])!=(1971,1873,194):
            raise ValueError("Source 8053 original raw K/event denominators changed")
        def checked(k):
            v=q[k];b=z.read(v["path"])
            if hash_(b)!=v["sha256"] or len(b)!=v["bytes"]:
                raise ValueError("Original 8053 inner private source bytes changed")
            return b
        raw=json.loads(checked("provider_source"))
        normal=list(csv.DictReader(io.StringIO(checked("normalized_price").decode("utf8"))))
        events=list(csv.DictReader(io.StringIO(checked("derived_events").decode("utf8"))))
    if (len(raw),len(normal),len(events))!=(1971,1873,194):
        raise ValueError("Original 8053 archived row counts changed")
    rawmap={x["date"]:x for x in raw}
    goodmap={x["date"]:i for i,x in enumerate(normal)}
    if len(rawmap)!=1971 or len(goodmap)!=1873 or any(a["date"]>=b["date"] for a,b in zip(raw,raw[1:])):
        raise ValueError("Original 8053 chronology/duplicate date source bad")
    positives=[r for r in raw if
        float(r["Trading_Volume"])>0 and float(r["Trading_money"])>0 and
        all(float(r[k])==0 for k in ("open","max","min","close"))]
    zeros=[r for r in raw if float(r["Trading_Volume"])==0 and
           all(float(r[k])==0 for k in ("open","max","min","close"))]
    if (len(positives),len(zeros))!=(19,79):
        raise ValueError("Original 8053 raw volume-but-noprice census drift")
    for day,vol,money in SAMPLES:
        row=rawmap.get(day)
        if not row or (float(row["Trading_Volume"]),float(row["Trading_money"]))!=(vol,money):
            raise ValueError("One of six frozen raw official review source values changed")
        if day in goodmap or any(float(row[k])!=0 for k in ("open","max","min","close")):
            raise ValueError("Wrong six source dates or newly invented price")
    exp=0
    rindex={x["date"]:i for i,x in enumerate(raw)}
    for e in events:
        t=e["date"]
        if t not in goodmap:raise ValueError("Frozen 8053 red+2x signal without valid priced T")
        p=goodmap[t]
        if p+5>=len(normal):continue
        source_between=raw[rindex[t]+1:rindex[normal[p+5]["date"]]]
        if any(float(x["open"])==0 for x in source_between):exp+=1
    if exp!=41:raise ValueError("Frozen 8053 T+5 original source anomaly exposure drifted")
    return {"raw_count":len(raw),"valid_count":len(normal),"events":len(events),
            "unpriced_positive_volume":len(positives),
            "unpriced_zero_volume":len(zeros),"h5_exposed_events":exp,
            "frozen_six_provider_rows":[{"day":day,"source_volume_shares":vol,
                  "source_money_provider_units":money,"source_open":None,
                  "source_close":None} for day,vol,money in SAMPLES]}

def endpoint(kind,when):
    if kind=="quote":
        if when not in MONTHS:raise ValueError("Month not preregistered")
        act="afterTrading/tradingStock"
        params={"code":CODE,"date":when,"response":"json"}
    elif kind=="status":
        if when not in DAYS:raise ValueError("Date not preregistered")
        act="afterTrading/chtm"
        params={"date":when,"response":"json"}
    else:raise ValueError("Unapproved TPEx request")
    return "https://"+SOURCE_DIR+"/www/zh-tw/"+act+"?"+urllib.parse.urlencode(params)

def official_roc(iso):
    d=date.fromisoformat(iso)
    return f"{d.year-1911}/{d.month:02d}/{d.day:02d}"

def parse_quote(body,month):
    try:j=json.loads(body)
    except (UnicodeError,ValueError):return {"classification":"UNPARSEABLE_JSON_UNKNOWN","quote":None}
    if not isinstance(j,dict) or j.get("stat")!="ok" or j.get("code")!=CODE or not isinstance(j.get("tables"),list):
        return {"classification":"WRONG_CODE_OR_SCHEMA_UNKNOWN","quote":None}
    keys=[(d,official_roc(d)) for d,_,_ in SAMPLES if d[:7].replace("-","/")==month[:7]]
    found=[]
    for tbl in j["tables"]:
        for row in tbl.get("data",[]) if isinstance(tbl,dict) else []:
            if not isinstance(row,list) or len(row)<7:continue
            for day,rday in keys:
                if row[0]==rday:
                    try:
                        v=int(str(row[1]).replace(",",""))
                        op=None if row[3] in ("--","－","") else float(str(row[3]).replace(",",""))
                        close=None if row[6] in ("--","－","") else float(str(row[6]).replace(",",""))
                    except (ValueError,TypeError):return {"classification":"UNKNOWN_UNPARSEABLE_OFFICIAL_ROW","quote":None}
                    found.append({"day":day,"official_roc_day":rday,
                                  "official_thousand_shares":v,"official_open":op,
                                  "official_close":close,"reported_name":j.get("name")})
    if len(found)!=len(keys):
        return {"classification":"MISSING_OR_DUPLICATE_SOURCE_QUOTE_DAY_UNKNOWN",
                "quote":found}
    return {"classification":"OFFICIAL_STOCK_MONTH_QUOTE_ROWS_FOUND",
            "quote":found}

def parse_status(body,reqdate):
    try:j=json.loads(body)
    except (UnicodeError,ValueError):return {"classification":"UNPARSEABLE_JSON_UNKNOWN","matches":[]}
    if not isinstance(j,dict) or not isinstance(j.get("tables"),list) or j.get("stat")!="ok":
        return {"classification":"UNRECOGNIZED_STATUS_SOURCE_UNKNOWN","matches":[]}
    if j.get("date") not in (reqdate,reqdate.replace("/",""),None):
        return {"classification":"SOURCE_DATE_MISMATCH_UNKNOWN","matches":[]}
    matches=[]
    for tbl in j["tables"]:
        if not isinstance(tbl,dict):continue
        fields=tbl.get("fields",[])
        rows=tbl.get("data",[])
        if not isinstance(fields,list) or not isinstance(rows,list):continue
        if "證券代號" not in fields or "證券名稱" not in fields:
            return {"classification":"UNKNOWN_STATUS_FIELDS","matches":[]}
        for row in rows:
            if not isinstance(row,list) or len(row)!=len(fields):continue
            v=dict(zip(fields,row))
            if str(v.get("證券代號","")).strip()==CODE:
                matches.append({
                    "name":v.get("證券名稱"),
                    "changed":v.get("變更交易"),
                    "periodic":v.get("分盤交易"),
                    "batch_minutes":v.get("分盤或管理股票撮合循環時間(分鐘)"),
                    "stopped":v.get("停止交易"),
                    "table_title":tbl.get("title"),
                })
    if not matches:return {"classification":"NO_8053_ROW_SPECIAL_STATUS_UNKNOWN","matches":[]}
    if len(matches)!=1:return {"classification":"DUPLICATE_CODE_STATUS_UNKNOWN","matches":matches}
    x=matches[0]
    yes=lambda s:str(s or "").strip() in ("Y","y","Ｙ","ｙ")
    if yes(x["stopped"]):state="OFFICIAL_STOPPED_ON_DATE"
    elif yes(x["periodic"]):state="OFFICIAL_PERIODIC_AUCTION_ON_DATE"
    elif yes(x["changed"]):state="OFFICIAL_ALTERED_TRADE_ON_DATE"
    else:state="PUBLISHED_OTHER_STATUS_UNVERIFIED"
    return {"classification":state,"matches":matches}

def get_official(url,getter=None):
    p=urllib.parse.urlsplit(url)
    if (p.scheme!="https" or p.netloc!=SOURCE_DIR
        or p.path not in ("/www/zh-tw/afterTrading/tradingStock",
                          "/www/zh-tw/afterTrading/chtm")):
        raise ValueError("Official host and actions strict allowlist violation")
    if getter:return getter(url)
    req=urllib.request.Request(url,headers={"Accept":"application/json",
        "User-Agent":"PrivateNoncommercialHistoric8053SourceAudit/1.0"})
    with urllib.request.urlopen(req,timeout=18) as f:
        if urllib.parse.urlsplit(f.geturl()).hostname!=SOURCE_DIR:
            raise ValueError("Cross-host redirect not permitted")
        return f.status,f.read(MAX_RESPONSE_BYTES+1)

def collect(source_zip,out,*,getter=None,sleep=time.sleep):
    original=read_source(source_zip)
    out.mkdir(parents=True,exist_ok=False)
    rows=[];blocked=False
    for kind,period in (("quote",MONTHS),("status",DAYS)):
        for when in period:
            if blocked:break
            uri=endpoint(kind,when)
            rec={"kind":kind,"requested":when,"url":uri,
                 "http":None,"source_file":None,"sha256":None,"bytes":None,
                 "classification":"SOURCE_NOT_VERIFIED","parsed":None}
            try:
                status,body=get_official(uri,getter)
                rec["http"]=status
                if len(body)>MAX_RESPONSE_BYTES:raise ValueError("Source exceeds fixed 1.5MB bound")
                if status in (403,429):
                    blocked=True;rec["classification"]="STOP_PROVIDER_BLOCK_403_429"
                elif status!=200:rec["classification"]="HTTP_NON200_UNCONFIRMED"
                else:
                    name=f"original_public_tpex/response_{len(rows)+1:02d}.json"
                    p=out/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)
                    v=parse_quote(body,when) if kind=="quote" else parse_status(body,when)
                    rec.update(source_file=name,sha256=hash_(body),bytes=len(body),
                               classification=v["classification"],parsed=v)
            except urllib.error.HTTPError as e:
                rec["http"]=e.code
                rec["classification"]="STOP_PROVIDER_BLOCK_403_429" if e.code in (403,429) else "HTTP_ERROR_UNCONFIRMED"
                if e.code in (403,429):blocked=True
            except (OSError,TimeoutError,ValueError,urllib.error.URLError) as e:
                rec.update(classification="SOURCE_UNAVAILABLE_UNCONFIRMED",
                           error_type=type(e).__name__)
            rows.append(rec)
            sleep(1.3)
        if blocked:break
    result={
        "schema_version":1,"state":"8053_SIX_PREREGISTERED_UNPRICED_PROVIDER_ROWS_AND_PUBLIC_TPEX_SOURCE_EVIDENCE_ONLY",
        "private_original_finmind_16_source_sha256":PRICE_SHA,
        "original_8053_denominators":original,
        "finite_source_requests_maximum":N_REQUESTS,
        "requests_performed":len(rows),"public_source_blocked":blocked,
        "original_public_tpex_response_audit":rows,
        "all_observed_source_status_is_expost_not_Tclose_signal":True,
        "missing_official_quote_or_special_status_row_does_not_prove_tradeability":True,
        "positive_source_volume_with_missing_ohlc_does_not_prove_real_trade_fill":True,
        "finmind_original_PRIVATE_NONCOMMERCIAL_ONLY":True,
        "no_new_finmind_or_paid_bulk_market_queries":True,
        **{k:False for k in NOT_PROVEN},
    }
    (out/"manifest.json").write_bytes(canon(result))
    (out/"quality_gate.json").write_bytes(canon({
        "status":"STOP_SOURCE_BLOCKED" if blocked else "STOP_REVIEW_REQUIRED",
        "errors":[],"not_investable_or_full_market_backtest":True,
        "historical_issuer_trading_status_for_all_days_verified":False}))
    return result

def verify(source_zip,out):
    orig=read_source(source_zip)
    m=json.loads((out/"manifest.json").read_bytes())
    issues=[]
    if m["private_original_finmind_16_source_sha256"]!=PRICE_SHA or m["original_8053_denominators"]!=orig:
        issues.append("Original private price source freeze changed")
    rows=m["original_public_tpex_response_audit"]
    if (len(rows)!=m["requests_performed"] or len(rows)>N_REQUESTS or
        m["finite_source_requests_maximum"]!=N_REQUESTS):
        issues.append("Official finite request count violated")
    for i,rec in enumerate(rows):
        if rec["url"]!=endpoint(rec["kind"],rec["requested"]):
            issues.append("Unknown public TPEx source action/month/date")
        if rec["source_file"]:
            p=out/rec["source_file"]
            if p.is_symlink() or not p.is_file():
                issues.append("Original public TPEx body missing")
                continue
            b=p.read_bytes()
            if hash_(b)!=rec["sha256"] or len(b)!=rec["bytes"]:
                issues.append("Original official response SHA/bytes changed")
            elif (parse_quote(b,rec["requested"]) if rec["kind"]=="quote"
                else parse_status(b,rec["requested"]))!=rec["parsed"]:
                issues.append("Original official TPEx source classification changed")
    if any(m.get(k) is not False for k in NOT_PROVEN):
        issues.append("Unsupported issuer membership/fill/strategy conclusion")
    gate=json.loads((out/"quality_gate.json").read_bytes())
    if gate.get("historical_issuer_trading_status_for_all_days_verified") is not False:
        issues.append("False issuer/day tradeability declaration")
    x={"status":"STOP_ERROR" if issues else gate["status"],"errors":issues,
       "original_public_bytes_and_private_source_verified":not issues,
       "actual_investable_fillability_proven":False}
    (out/"independent_qa.json").write_bytes(canon(x))
    return x

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--original-price-zip",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--verify",action="store_true")
    a=ap.parse_args()
    source=a.original_price_zip.read_bytes()
    if a.verify:
        x=verify(source,a.out);print(json.dumps(x,ensure_ascii=False,sort_keys=True))
        return 2 if x["status"]=="STOP_ERROR" else 0
    x=collect(source,a.out)
    print(json.dumps({"source_code":CODE,"status":"STOP_REVIEW_REQUIRED",
        "requests":x["requests_performed"],"blocked":x["public_source_blocked"],
        "original_h5_affected_events":x["original_8053_denominators"]["h5_exposed_events"],
        "classified":{a:sum(r["classification"]==a for r in x["original_public_tpex_response_audit"])
            for a in set(r["classification"] for r in x["original_public_tpex_response_audit"])},
    },ensure_ascii=False,sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
