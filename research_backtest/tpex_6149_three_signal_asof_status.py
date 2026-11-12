"""Source-pinned 6149 three REAL T-close signals vs public official TPEx PIT status.

Uses original noncommercial FinMind 16-code source only to identify *previously*
frozen T/T+1 dates. Six public official TPEx historical CHTM status GETs and
two fixed single-stock Apr/May monthly quote GETs, NO bulk/new FinMind calls.
An absent status row is UNKNOWN, NEVER "normal trading". T+1 state is
an observed T+1 QA label, NOT an input available at T close.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from research_backtest.historic_exit_sixteen_tminus1_controls import (
    PRICE_SOURCE_ZIP_SHA256, unpack_pinned_price_archive,
    replay as replay_original_price, canonical_json, digest,
)
from research_backtest.historic_exit_sixteen_price_coverage import (
    COHORT_ARCHIVE_SHA, verified_cohort_zip,
)
from research_backtest.tpex_6149_verified_chtm_source import (
    SOURCE_ZIP_SHA as PREVIOUS_OFFICIAL_ZIP_SHA,
    pinned_source as original_official_quote_source,
)
from research_backtest.tpex_6149_official_status_probe import summarize

STOCK="6149"
OFFICIAL_HOST="www.tpex.org.tw"
STATUS_ACTION="afterTrading/chtm"
QUOTES_ACTION="afterTrading/tradingStock"
STOCK_DATES=(
    ("2008-04-25","2008-04-28"),
    ("2008-05-12","2008-05-13"),
    ("2008-06-05","2008-06-06"),
)
STATUS_DAYS=tuple(sorted(set(d.replace("-","/") for p in STOCK_DATES for d in p)))
MONTHS=("2008/04/01","2008/05/01")
MAX_CALLS=8
MAX_BODY=1500000
SOURCE_SNAPSHOT_DAY="2008-04-09"
STATE="6149_THREE_FROZEN_SOURCE_SIGNALS_OFFICIAL_T_AND_TPLUS1_EVIDENCE_ONLY"
NO_PROOF=(
    "absence_from_CHMT_proves_normal_tradability",
    "historical_official_limit_order_fill_verified",
    "every_6149_past_issuer_day_identity_and_class_verified",
    "all_16_code_per_session_broker_status_verified",
    "full_TWSE_TPEx_marketwide_PIT_eligible_universe_verified",
    "net_profit_after_adjusted_cashflows_fees_and_taxes_verified",
)

def url(kind,when):
    if kind=="status":
        if when not in STATUS_DAYS:raise ValueError("Unregistered historic status date")
        action=STATUS_ACTION
        params={"date":when,"response":"json"}
    elif kind=="monthly_quote":
        if when not in MONTHS:raise ValueError("Unregistered original month")
        action=QUOTES_ACTION
        params={"code":STOCK,"date":when,"response":"json"}
    else:
        raise ValueError("Source category forbidden")
    return "https://"+OFFICIAL_HOST+"/www/zh-tw/"+action+"?"+urllib.parse.urlencode(params)

def read_body(url,*,getter=None):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!="https" or parsed.netloc!=OFFICIAL_HOST or not parsed.path.startswith(
        ("/www/zh-tw/"+STATUS_ACTION,"/www/zh-tw/"+QUOTES_ACTION)
    ):
        raise ValueError("Only predeclared official TPEx source is allowed")
    if getter is not None:return getter(url)
    request=urllib.request.Request(url,headers={
        "Accept":"application/json","User-Agent":"PrivateResearchHistoricCompanyStatusQA/1.0"})
    with urllib.request.urlopen(request,timeout=18) as response:
        if urllib.parse.urlsplit(response.geturl()).hostname!=OFFICIAL_HOST:
            raise ValueError("Cross-host redirect forbidden")
        return response.status,response.read(MAX_BODY+1)

def parse_status(data,expected_day):
    try: obj=json.loads(data)
    except (UnicodeError,ValueError):return {"state":"UNPARSEABLE_JSON","matched":[]}
    if not isinstance(obj,dict) or obj.get("stat")!="ok" or not isinstance(obj.get("tables"),list):
        return {"state":"UNRECOGNIZED_OFFICIAL_STATUS_SHAPE","matched":[]}
    if obj.get("date") not in (expected_day,expected_day.replace("/",""),None):
        return {"state":"SOURCE_DATE_MISMATCH_UNVERIFIED","matched":[]}
    found=[]
    for table in obj["tables"]:
        if not isinstance(table,dict):continue
        fields=table.get("fields",[])
        rows=table.get("data",[])
        if not isinstance(fields,list) or not isinstance(rows,list):continue
        expected={
            "證券代號","證券名稱","變更交易","分盤交易",
            "分盤或管理股票撮合循環時間(分鐘)","停止交易"
        }
        if not expected.issubset(set(fields)):continue
        if len(fields)!=len(set(fields)):continue
        for r in rows:
            if not isinstance(r,list) or len(r)!=len(fields):continue
            d=dict(zip(fields,r))
            if str(d["證券代號"]).strip()!=STOCK:continue
            if any(x.strip() for x in d.values() if isinstance(x,str) and "invalid" in x.lower()):
                return {"state":"INVALID_RAW_SOURCE_FIELD","matched":[]}
            found.append({
                "reported_name":str(d["證券名稱"]),
                "changed_trading":str(d["變更交易"]).strip(),
                "periodic_trading":str(d["分盤交易"]).strip(),
                "batch_interval_minutes":str(d["分盤或管理股票撮合循環時間(分鐘)"]).strip(),
                "stopped_trading":str(d["停止交易"]).strip(),
                "table_title":str(table.get("title","")),
            })
    if len(found)>1:return {"state":"DUPLICATED_STATUS_ROW_UNVERIFIED","matched":found}
    if not found:return {"state":"NO_6149_ROW_UNCONFIRMED","matched":[]}
    d=found[0]
    if d["stopped_trading"] in ("Y","Ｙ","y","ｙ"):
        state="STOPPED_ON_QUERIED_DATE"
    elif d["periodic_trading"] in ("Y","Ｙ","y","ｙ"):
        state="PERIODIC_AUCTION_ON_QUERIED_DATE"
    elif d["changed_trading"] in ("Y","Ｙ","y","ｙ"):
        state="ALTERED_TRADE_ON_QUERIED_DATE"
    else:state="PUBLISHED_ROW_OTHER_STATUS_UNVERIFIED"
    return {"state":state,"matched":found}

def parse_quote(data,month):
    try: obj=json.loads(data)
    except (UnicodeError,ValueError):return {"state":"UNPARSEABLE_JSON","matched":[]}
    if not isinstance(obj,dict) or obj.get("code")!=STOCK or obj.get("stat")!="ok":
        return {"state":"WRONG_CODE_OR_SCHEMA","matched":[]}
    tabs=obj.get("tables",[])
    if not isinstance(tabs,list):return {"state":"UNRECOGNIZED_QUOTE_TABLE","matched":[]}
    dates={d.replace("-","/") for p in STOCK_DATES for d in p if d.replace("-","/").startswith(month[:7])}
    dates_roc={(str(int(d[:4])-1911)+d[4:]) for d in dates}
    found=[]
    for t in tabs:
        if not isinstance(t,dict) or not isinstance(t.get("data"),list):continue
        for r in t["data"]:
            if not isinstance(r,list) or len(r)<9:continue
            if r[0] not in dates_roc:continue
            try:
                vol=int(str(r[1]).replace(",",""))
                open_=None if r[3]=="--" else float(str(r[3]).replace(",",""))
                close=None if r[6]=="--" else float(str(r[6]).replace(",",""))
            except (ValueError,TypeError):continue
            found.append({
                "official_roc_date":r[0],"trade_volume_thousand_shares":vol,
                "quoted_open":open_,"quoted_close":close,
                "zero_trade_quote":vol==0 and open_ is None and close is None,
            })
    return {"state":"OFFICIAL_MONTHLY_QUOTE_DATES_REPLAYED" if found else
            "NO_FIXED_DATES_QUOTED_UNCONFIRMED",
            "matched":found,"reported_issuer_name":obj.get("name")}

def orig_stock_events(cohort_zip,price_zip,official_zip):
    if (digest(cohort_zip)!=COHORT_ARCHIVE_SHA or
        digest(price_zip)!=PRICE_SOURCE_ZIP_SHA256 or
        digest(official_zip)!=PREVIOUS_OFFICIAL_ZIP_SHA):
        raise ValueError("One of three original source ZIP SHA256 pins mismatched")
    verified_cohort_zip(cohort_zip)
    previous=original_official_quote_source(official_zip)
    if previous["2008/06/01"]["official_rows"]!=21:
        raise ValueError("Previously sourced 6149 June official quoted month changed")
    with tempfile.TemporaryDirectory(prefix="historic6149-three-real-signals-") as tmp:
        root=Path(tmp)
        unpack_pinned_price_archive(price_zip,root)
        m,events,_=replay_original_price(root,cohort_zip)
        if len(events)!=2232:raise ValueError("Frozen full 16-code source event denominator changed")
        code_events=[e for e in events if e["stock_id"]==STOCK]
        if len(code_events)!=75:raise ValueError("Frozen 6149 source denominator changed")
        eligible=[e for e in code_events if e["event_day"]>=SOURCE_SNAPSHOT_DAY]
        if tuple(sorted(e["event_day"] for e in eligible))!=tuple(x[0] for x in STOCK_DATES):
            raise ValueError("Prior frozen 6149 source event days changed")
        source_manifest=json.loads((root/"manifest.json").read_bytes())
        item=next(x for x in source_manifest["quality"] if x["stock_id"]==STOCK)
        filepath=root/item["normalized_price"]["path"]
        blob=filepath.read_bytes()
        if digest(blob)!=item["normalized_price"]["sha256"]:
            raise ValueError("Original provider normalized 6149 source SHA mismatch")
        bars=list(csv.DictReader(io.StringIO(blob.decode("utf8"),newline="")))
        ix={b["date"]:i for i,b in enumerate(bars)}
        out=[]
        for (day,next_day) in STOCK_DATES:
            i=ix[day]
            if bars[i+1]["date"]!=next_day or not any(
                int(e["t_index"])==i and e["event_day"]==day for e in eligible):
                raise ValueError("Frozen 6149 event or T+1 observed day/index changed")
            for session,kind in ((bars[i],"T"),(bars[i+1],"Tplus1")):
                out.append({
                    "day":session["date"],"leg":kind,"original_signal_T":day,
                    "provider_open":float(session["open"]),
                    "provider_close":float(session["close"]),
                    "provider_volume_shares":int(session["volume_shares"]),
                    "asof_T_close_feature_status":kind=="T",
                })
        return out

def roc_from_iso(day):
    """A provider 2008-04-25 date maps to official ROC 97/04/25."""
    import datetime
    parsed=datetime.date.fromisoformat(day)
    return f"{parsed.year-1911}/{parsed.month:02d}/{parsed.day:02d}"

def collect(cohort_zip,price_zip,official_zip,out,*,getter=None,sleep=time.sleep):
    original_legs=orig_stock_events(cohort_zip,price_zip,official_zip)
    out.mkdir(parents=True,exist_ok=False)
    logs=[];blocked=False
    for kind,items in (("status",STATUS_DAYS),("monthly_quote",MONTHS)):
        for item in items:
            if blocked:break
            u=url(kind,item)
            row={"kind":kind,"request":item,"url":u,"http_status":None,
                 "state":"NOT_REQUESTED","bytes":None,"sha256":None,
                 "raw_source_file":None,"parsed":None}
            try:
                status,body=read_body(u,getter=getter)
                row["http_status"]=status
                if len(body)>MAX_BODY:raise ValueError("Bounded public source too large")
                if status in (403,429):
                    blocked=True;row["state"]="STOP_BLOCKED"
                elif status!=200:row["state"]="HTTP_NON200_UNCONFIRMED"
                else:
                    name=f"official_original/{len(logs)+1:02d}.json"
                    f=out/name;f.parent.mkdir(exist_ok=True)
                    f.write_bytes(body)
                    parsed=parse_status(body,item) if kind=="status" else parse_quote(body,item)
                    row.update({"state":"ORIGINAL_SOURCE_PRESERVED","bytes":len(body),
                        "sha256":hashlib.sha256(body).hexdigest(),"raw_source_file":name,
                        "parsed":parsed})
            except urllib.error.HTTPError as e:
                row["http_status"]=e.code
                row["state"]="STOP_BLOCKED" if e.code in (403,429) else "HTTP_ERROR_UNCONFIRMED"
                if e.code in (403,429):blocked=True
            except (OSError,ValueError,TimeoutError,urllib.error.URLError) as e:
                row.update(state="SOURCE_UNAVAILABLE_UNCONFIRMED",error_type=type(e).__name__)
            logs.append(row)
            sleep(1.3)
        if blocked:break
    status={r["request"]:r.get("parsed") for r in logs if r["kind"]=="status"}
    quotes={r["request"]:r.get("parsed") for r in logs if r["kind"]=="monthly_quote"}
    rows=[]
    for leg in original_legs:
        day=leg["day"]
        stat=status.get(day.replace("-","/"))
        month=day[:7].replace("-","/")+"/01"
        quote=quotes.get(month) if month in MONTHS else None
        if quote is None and month=="2008/06/01":
            # June OFFICIAL quote exists in the previously pinned archive;
            # do not pretend we fetched it again.
            hist=original_official_quote_source(official_zip)["2008/06/01"]
            roc=roc_from_iso(day)
            target=next((r for r in hist["all_days"] if r["roc_day"]==roc),None)
            quote={"state":"PINNED_PRIOR_PUBLIC_JUNE_OFFICIAL_QUOTE",
                "matched":[{
                    "official_roc_date":roc,
                    "trade_volume_thousand_shares":target["volume_1000_shares"],
                    "quoted_open":None if target["raw_open"]=="--" else float(target["raw_open"]),
                    "quoted_close":None if target["raw_close"]=="--" else float(target["raw_close"]),
                    "zero_trade_quote":target["no_transaction_quote"],
                }]} if target else {"state":"NO_FIXED_DATES_QUOTED_UNCONFIRMED","matched":[]}
        roc=roc_from_iso(day)
        qr=next((z for z in (quote or {}).get("matched",[]) if z["official_roc_date"]==roc),None)
        st=(stat or {}).get("state","SOURCE_UNAVAILABLE_UNCONFIRMED")
        row={
            **leg, "official_status":st,
            "official_status_row":(stat or {}).get("matched",[]),
            "tplus1_status_NOT_known_at_T_close":leg["leg"]=="Tplus1",
            "official_quoted_row_found":qr is not None,
            "official_quote":qr,
            "official_to_provider_open_price_same":(
                abs(qr["quoted_open"]-leg["provider_open"])<1e-7
                if qr and qr["quoted_open"] is not None else None),
            "official_volume_thousand_shares_rounding_diff":(
                leg["provider_volume_shares"]-1000*qr["trade_volume_thousand_shares"]
                if qr and qr["trade_volume_thousand_shares"] is not None else None),
            "can_ex_ante_assume_full_executable_buy_fill":False,
        }
        rows.append(row)
    result={
        "schema_version":1,"state":STATE,
        "original_cohort_sha256":COHORT_ARCHIVE_SHA,
        "original_16_price_sha256":PRICE_SOURCE_ZIP_SHA256,
        "previous_official_6149_source_sha256":PREVIOUS_OFFICIAL_ZIP_SHA,
        "source_original_6149_events":75,
        "source_original_full_market_events":2232,
        "source_frozen_post_2008_04_09_signals":3,
        "frozen_original_source_T_and_Tplus1":list(STOCK_DATES),
        "precommitted_requests":[{"kind":k,"when":x} for k,xs in
            (("status",STATUS_DAYS),("monthly_quote",MONTHS)) for x in xs],
        "performed_requests":len(logs),"max_requests":MAX_CALLS,
        "source_blocked":blocked,"original_responses":logs,
        "six_original_legs_with_bitemporal_status":rows,
        "status_at_T_is_dated_source_snapshot_not_original_preregistered_strategy_feature":True,
        "status_at_Tplus1_not_an_asof_T_signal":True,
        "one_status_row_does_not_automatically_prove_order_fillability":True,
        "no_6149_row_means_unknown_not_normal":True,
        "original_price_signal_or_matched_control_unchanged":True,
        "all_historical_zero_volume_market_session_handling_still_requires_exchange_calendar":True,
        "finmind_original_free_private_noncommercial_only":True,
        **{k:False for k in NO_PROOF},
    }
    (out/"manifest.json").write_bytes(canonical_json(result))
    (out/"quality_gate.json").write_bytes(canonical_json({
        "status":"STOP_SOURCE_BLOCKED" if blocked else "STOP_REVIEW_REQUIRED",
        "errors":[],"executable_pnl_verified":False,
        "full_issuer_day_market_universe_verified":False,
    }))
    return result

def verify(out):
    m=json.loads((out/"manifest.json").read_bytes())
    errs=[]
    if m["performed_requests"]!=len(m["original_responses"]) or len(
        m["original_responses"])>MAX_CALLS:errs.append("Unbounded request count")
    for row in m["original_responses"]:
        if row["url"]!=url(row["kind"],row["request"]):
            errs.append("Source URL or date not on frozen whitelist")
        if row["raw_source_file"]:
            p=out/row["raw_source_file"]
            if p.is_symlink() or not p.is_file():
                errs.append("Original official file missing")
            else:
                b=p.read_bytes()
                if hashlib.sha256(b).hexdigest()!=row["sha256"] or len(b)!=row["bytes"]:
                    errs.append("Original official raw source hash changed")
                elif (parse_status(b,row["request"]) if row["kind"]=="status"
                      else parse_quote(b,row["request"]))!=row["parsed"]:
                    errs.append("Original official source parse changed")
    # Independently rebuild each six-row official status label from archived
    # original response bytes; never trust a potentially modified manifest
    # summary that may quietly relabel restricted T+1 as normal trade.
    status_parsed={r["request"]:r["parsed"] for r in m["original_responses"]
                   if r["kind"]=="status" and r["parsed"] is not None}
    legs=m.get("six_original_legs_with_bitemporal_status",[])
    if (len(legs)!=6 or
        {(r.get("original_signal_T"),r.get("day"),r.get("leg")) for r in legs}
        != {(t,t,"T") for t,_ in STOCK_DATES} |
           {(t,nextday,"Tplus1") for t,nextday in STOCK_DATES}):
        errs.append("Frozen six source T/T+1 legs changed")
    for leg in legs:
        d=leg.get("day","").replace("-","/")
        fresh=status_parsed.get(d)
        if fresh:
            if (leg.get("official_status")!=fresh.get("state") or
                leg.get("official_status_row")!=fresh.get("matched")):
                errs.append("Official T/T+1 status row mismatches archived public source")
        expected_tplus1=(leg.get("leg")=="Tplus1")
        if leg.get("tplus1_status_NOT_known_at_T_close") is not expected_tplus1:
            errs.append("Post-event T+1 status illegally labelled as known at T close")
        if leg.get("can_ex_ante_assume_full_executable_buy_fill") is not False:
            errs.append("Unproven full order fill claimed")
    if any(m.get(k) is not False for k in NO_PROOF):
        errs.append("Claimed unverified live fills or market universe")
    report={"status":"STOP_ERROR" if errs else
            ("STOP_SOURCE_BLOCKED" if m["source_blocked"] else "STOP_REVIEW_REQUIRED"),
        "errors":errs,"historical_six_legs_raw_official_source_replayed":not errs,
        "tplus1_open_fill_guaranteed":False}
    (out/"independent_qa.json").write_bytes(canonical_json(report))
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--cohort-zip",type=Path,required=True)
    p.add_argument("--price-zip",type=Path,required=True)
    p.add_argument("--official-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    x=p.parse_args()
    if x.verify:
        v=verify(x.out)
        print(json.dumps(v,ensure_ascii=False,sort_keys=True))
        return 2 if v["status"]=="STOP_ERROR" else 0
    v=collect(x.cohort_zip.read_bytes(),x.price_zip.read_bytes(),
              x.official_zip.read_bytes(),x.out)
    print(json.dumps({
        "performed":v["performed_requests"],
        "blocked":v["source_blocked"],
        "frozen_events":v["source_frozen_post_2008_04_09_signals"],
        "status_counts":{x:sum(r["official_status"]==x for r in
                             v["six_original_legs_with_bitemporal_status"])
                         for x in set(r["official_status"] for r in
                                    v["six_original_legs_with_bitemporal_status"])},
        "official_quote_matches":sum(r["official_quoted_row_found"] for r in
                                     v["six_original_legs_with_bitemporal_status"]),
        "quality":"STOP_REVIEW_REQUIRED",
    },ensure_ascii=False,sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
