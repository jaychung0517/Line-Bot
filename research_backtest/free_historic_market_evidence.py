"""PRIVATE noncommercial FinMind Free historical exit, action and market benchmark probe.

Predeclared 13 bounded API requests; no all-stock price bulk, no raw source
redistribution, no paid API bypass or live order logic. Source discovery
only: no PIT ordinary-share census, total-return adjustment or PnL.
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
import urllib.parse
import urllib.request
from pathlib import Path

API="https://api.finmindtrade.com/api/v4/data"
LICENSE="FinMind Free PRIVATE NONCOMMERCIAL; attribution FinMind"
LOCKS=("complete_historic_twse_tpex_issuer_day_verified",
       "ordinary_share_pit_legal_identity_verified",
       "historic_delisted_universe_comprehensive_verified",
       "corporate_actions_fully_adjusted",
       "security_return_index_benchmark_validated",
       "trading_costs_and_fills_verified",
       "investable_strategy_pnl_verified",
       "full_market_2006_2025_backtest_enabled")
# The eight preselected names are carried from earlier source research,
# not selected from the outcome data to be downloaded.
EIGHT=("1101","1216","2882","2454","3454","4733","3080","2479")
EX_POST_EXIT_LEADS={"3454":"2026-03-27","4733":"2016-08-31",
                    "3080":"2013-02-01","2479":"2007-12-24"}
# Free docs provide global delisting and global split/par-value,
# benchmark data_id TAIEX / TPEx, per-stock capital reduction.
PLAN=(
 ("delisting_all","TaiwanStockDelisting",None,None,None),
 ("market_taiex","TaiwanStockTotalReturnIndex","TAIEX","2003-01-01","2025-12-31"),
 ("market_tpex","TaiwanStockTotalReturnIndex","TPEx","2003-01-01","2025-12-31"),
 *((f"reduction_{s}","TaiwanStockCapitalReductionReferencePrice",s,
    "2011-01-01","2025-12-31") for s in EIGHT),
 ("split_global","TaiwanStockSplitPrice",None,None,None),
 ("parvalue_global","TaiwanStockParValueChange",None,"2020-01-01","2025-12-31"),
)
MAX_ROWS=25000
MAX_BYTES=16000000


def sha(blob:bytes)->str:
    return hashlib.sha256(blob).hexdigest()


def canon(rows):
    if not isinstance(rows,list) or len(rows)>MAX_ROWS or any(not isinstance(r,dict) for r in rows):
        raise ValueError("FinMind response not bounded list of objects")
    blob=(json.dumps(rows,ensure_ascii=False,sort_keys=True,
                     separators=(",",":"),allow_nan=False)+"\n").encode("utf-8")
    if len(blob)>MAX_BYTES:
        raise ValueError("Provider response beyond safety cap")
    return blob


def fetch(dataset:str, data_id:str|None, start:str|None, end:str|None):
    params={"dataset":dataset}
    if data_id is not None:params["data_id"]=data_id
    if start is not None:params["start_date"]=start
    if end is not None:params["end_date"]=end
    uri=API+"?"+urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            req=urllib.request.Request(uri,headers={
                "User-Agent":"TWVolumeResearch/finmind-free-archive-inventory"})
            with urllib.request.urlopen(req,timeout=25) as response:
                envelope=json.load(response)
            if not isinstance(envelope,dict) or str(envelope.get("status"))!="200":
                raise ValueError("Provider returned non-success status for "+dataset)
            return envelope["data"]
        except urllib.error.HTTPError as exc:
            # Explicitly do not retry permission errors/402 or 400.
            if exc.code not in (429,500,502,503,504) or attempt==2:
                raise RuntimeError("Provider HTTP "+str(exc.code)+" for "+dataset) from exc
        except (urllib.error.URLError,TimeoutError) as exc:
            if attempt==2:raise RuntimeError("Provider connection failure: "+dataset) from exc
        time.sleep(2**attempt)
    raise RuntimeError("Provider retries exhausted")


def parse_day(value):
    day=str(value)
    dt.date.fromisoformat(day)
    return day


def inspect_rows(spec, rows):
    """Strict schema validation when observed; empty remains unavailable evidence."""
    key,dataset,code,start,end=spec
    days=[]
    codes=set()
    eligible_codes=set()
    historic_rows=0
    for r in rows:
        if "date" not in r:
            raise ValueError("Original dataset lacks date: "+key)
        day=parse_day(r["date"])
        # Global sources may contain rows newer than historic study cutoff.
        if start is not None and day<start or end is not None and day>end:
            raise ValueError("Provider returned out-of-request date: "+key)
        stock=str(r.get("stock_id",""))
        if not stock:raise ValueError("Source record missing stock_id: "+key)
        if code is not None and stock!=code:
            raise ValueError("Source id mismatch: "+key)
        if dataset=="TaiwanStockTotalReturnIndex":
            price=float(r["price"])
            if not math.isfinite(price) or price<=0:
                raise ValueError("Nonpositive/nonfinite benchmark value")
        if dataset=="TaiwanStockDelisting" and not re.fullmatch(r"[0-9A-Za-z]{4,10}",stock):
            raise ValueError("Unrecognized historic delisting stock ID")
        days.append(day)
        codes.add(stock)
        if "2006-01-01"<=day<="2025-12-31":
            historic_rows+=1
            eligible_codes.add(stock)
    if dataset=="TaiwanStockTotalReturnIndex" and len(set(days))!=len(days):
        raise ValueError("Duplicate benchmark observation date")
    return {
        "original_records":len(rows),
        "distinct_code_count":len(codes),
        "historic_2006_2025_records":historic_rows,
        "historic_2006_2025_distinct_codes":len(eligible_codes),
        "minimum_date":min(days) if days else None,
        "maximum_date":max(days) if days else None,
        "empty_is_unknown_not_no_historic_events":len(rows)==0,
        "preselected_eight_in_source":sorted(codes.intersection(EIGHT)),
        "exit_lead_code_matches":{
            k:sorted({str(r["date"]) for r in rows if str(r.get("stock_id"))==k})
            for k in EX_POST_EXIT_LEADS if k in codes
        } if dataset=="TaiwanStockDelisting" else {},
    }


def derive_summary(results):
    found={r["key"]:r for r in results}
    dels=found["delisting_all"]
    indexes={k:found[k] for k in ("market_taiex","market_tpex")}
    action_sources=[found[f"reduction_{k}"] for k in EIGHT]
    return {
        "fixed_requests":len(PLAN),
        "datasets_response_ok":sum(r["status"]=="SOURCE_REPLAYABLE" for r in results),
        "datasets_error":sum(r["status"]=="SOURCE_UNAVAILABLE_REVIEW" for r in results),
        "delisted_2006_2025_source_rows":dels.get("observed",{}).get("historic_2006_2025_records"),
        "delisted_2006_2025_source_distinct_codes":dels.get("observed",{}).get("historic_2006_2025_distinct_codes"),
        "delisted_source_status":dels["status"],
        "benchmark_observations":{
            k:r.get("observed",{}).get("original_records")
            for k,r in indexes.items()},
        "benchmarks_usable":all(r.get("observed",{}).get("original_records",0)>500
                               for r in indexes.values()),
        "reduction_8code_observations":sum(r.get("observed",{}).get("original_records",0)
                                         for r in action_sources),
        "reduction_successful_8codes":sum(r["status"]=="SOURCE_REPLAYABLE"
                                         for r in action_sources),
        "unavailable_keys":[r["key"] for r in results if r["status"]!="SOURCE_REPLAYABLE"],
        "preselected_eight_codes":list(EIGHT),
        "ex_post_exit_leads_unverified_legal_identity":EX_POST_EXIT_LEADS,
        "global_split_source_rows":found["split_global"].get("observed",{}).get("original_records"),
        "global_parvalue_source_rows":found["parvalue_global"].get("observed",{}).get("original_records"),
    }


def run(out:Path,fetch_fn=fetch,sleep_fn=time.sleep):
    out.mkdir(parents=True,exist_ok=False)
    outcomes=[]
    for key,dataset,code,start,end in PLAN:
        entry={"key":key,"dataset":dataset,"data_id":code,"start_date":start,
               "end_date":end,"status":"SOURCE_UNAVAILABLE_REVIEW"}
        try:
            records=fetch_fn(dataset,code,start,end)
            blob=canon(records)
            observed=inspect_rows((key,dataset,code,start,end),records)
            rel=f"private_provider_data/{key}.json"
            p=out/rel
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(blob)
            entry.update(status="SOURCE_REPLAYABLE",path=rel,
                         sha256=sha(blob),bytes=len(blob),observed=observed)
        except (ValueError,TypeError,KeyError,OSError,OverflowError,RuntimeError) as exc:
            entry["failure_type"]=type(exc).__name__
            entry["failure_detail"]=str(exc)[:180]
        outcomes.append(entry)
        sleep_fn(1)
    document={
        "schema_version":1,
        "state":"FREE_NONCOMMERCIAL_MARKET_EXIT_ACTION_BENCHMARK_SOURCE_INVENTORY_ONLY",
        "license":LICENSE,
        "source_homepage":"https://finmind.github.io/Pricing/",
        "source_fundamental_docs":"https://finmind.github.io/tutor/TaiwanMarket/Fundamental/",
        "source_technical_docs":"https://finmind.github.io/tutor/TaiwanMarket/Technical/",
        "private_source_canonical_json_not_original_http_response_bytes":True,
        "fixed_requests_preplanned_before_new_observations":True,
        "zero_paid_bulk_stock_price_requests":True,
        "finmind_delisting_source_not_verified_historical_issuer_day_census":True,
        "free_benchmark_index_not_individual_stock_total_return":True,
        "partial_corporate_action_reference_not_full_adjustment":True,
        "fixed_plan":[dict(key=k,dataset=d,data_id=i,start_date=s,end_date=e)
                      for k,d,i,s,e in PLAN],
        "requests":outcomes,
        "summary":derive_summary(outcomes),
        **{k:False for k in LOCKS},
    }
    (out/"manifest.json").write_text(json.dumps(document,sort_keys=True,
        indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return document


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,default=Path("finmind-free-market-history-evidence"))
    args=p.parse_args()
    m=run(args.out)
    print(json.dumps({"state":m["state"],"summary":m["summary"]},ensure_ascii=False))


if __name__=="__main__":
    main()
