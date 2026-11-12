"""Independent fail-closed verification of preselected 8-stock historic source inventory.

Valid availability evidence remains STOP_REVIEW_REQUIRED, never treated as
proof of full-market PIT issuer-day eligibility or investable returns.
"""
from __future__ import annotations
import argparse,csv,datetime as dt,hashlib,io,json,math,sys
from pathlib import Path
from research_backtest.phase1 import (
    BAR_FIELDS,EVENT_FIELDS,normalize_bars,event_rows
)
from research_backtest.diverse_issuer_real_source_inventory import (
    PLAN,RESEARCH_LOCKS,DATA_LICENSE,MIN_WARMUP,canonical,sha,
)

def expected_bytes(fields,rows):
    f=io.StringIO(newline="")
    writer=csv.DictWriter(f,fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode("utf-8")

def replay(root):
    errors=[]
    manifest=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("schema_version")!=1 or
        manifest.get("state")!="DIVERSIFIED_EIGHT_CODE_HISTORICAL_SOURCE_INVENTORY_ONLY"
        or manifest.get("rights")!=DATA_LICENSE or
        manifest.get("min_history")!=MIN_WARMUP or
        manifest.get("source_cohorts_not_random_historical_issuer_census") is not True
        or manifest.get("provider_finmind_limits_no_whole_market_free_download") is not True):
        errors.append("Source inventory identity/licensing/strict scope mismatch")
    for k in RESEARCH_LOCKS:
        if manifest.get(k) is not False:
            errors.append("Unsupported PIT/whole-market return assertion: "+k)
    fixed=[dict(code=c,cohort=k,start=s,end=e,evaluate_from=v,
                retrospective_exit=d) for c,k,s,e,v,d in PLAN]
    if manifest.get("plans")!=fixed:
        errors.append("Preselected eight-code time windows changed")
    quality=manifest.get("quality")
    if not isinstance(quality,list) or len(quality)!=len(PLAN):
        errors.append("Exactly eight predetermined per-code QA entries required")
        quality=[]
    if [x.get("code") for x in quality] != [x[0] for x in PLAN]:
        errors.append("Unanticipated/missing code in frozen list")
    aggregate=dict(source_records_observed=0,usable_bars_observed=0,
                   events_observed=0,codes_with_500_prior_bars=0,
                   codes_with_events=0,missing=[],requests_failed=[],
                   exit_covered=0)
    for item,plan in zip(quality,PLAN):
        code,cohort,start,end,evaluate,delist=plan
        if any(item.get(k)!=v for k,v in {
            "code":code,"sector_cohort":cohort,"start_date":start,
            "end_date":end,"evaluate_from":evaluate,
            "retrospective_twse_termination_code_date":delist,
            "issuer_identity_on_historical_day_verified":False,
            "dataset_permission_scope":DATA_LICENSE}.items()):
            errors.append("Unverified date/issuer identity scope for "+code)
            continue
        source=item.get("original_source_files") or {}
        derived=item.get("derived_source_files") or {}
        bodies={}
        for kind,info in source.items():
            if kind not in ("price","dividend"):
                errors.append("Unexpected source response kind "+kind)
                continue
            if info.get("path")!=f"original_provider/{code}_{kind}.json":
                errors.append("Provider source path substituted "+code)
                continue
            p=root/info["path"]
            if p.is_symlink() or not p.is_file():
                errors.append("Missing/symlinked source "+code)
                continue
            b=p.read_bytes()
            if sha(b)!=info.get("sha256") or len(b)!=info.get("bytes"):
                errors.append("Provider source SHA256 or length mismatch "+code)
                continue
            try:
                result=json.loads(b.decode("utf-8"))
                if canonical(result)!=b:raise ValueError("Source not canonical")
                bodies[kind]=result
            except (ValueError,UnicodeError,TypeError):
                errors.append("Provider source cannot be reparsed "+code)
        for kind,info in derived.items():
            name=("normalized/"+code+".csv" if kind=="bars"
                  else "derived_events/"+code+".csv" if kind=="events" else "")
            if info.get("path")!=name or not name:
                errors.append("Derived file path substituted "+code)
                continue
            p=root/name
            if p.is_symlink() or not p.is_file():
                errors.append("Derived source file missing "+code)
                continue
            b=p.read_bytes()
            if sha(b)!=info.get("sha256") or len(b)!=info.get("bytes"):
                errors.append("Derived file SHA256 mismatch "+code)
        if item.get("status")=="SOURCE_ERROR_REVIEW":
            aggregate["requests_failed"].append(code)
            aggregate["missing"].append(code)
            continue
        if "price" not in bodies:
            errors.append("Successful price status lacks independently replayable provider data "+code)
            continue
        try:
            bars,bad=normalize_bars(bodies["price"],code)
            if bars and (bars[0]["date"]<start or bars[-1]["date"]>end):
                raise ValueError("Provider series exceeds requested date")
            if delist and any(bar["date"]>=delist for bar in bars):
                raise ValueError("Stock-code bars after retrospective termination need issuer review")
            if item.get("price_records_returned")!=len(bodies["price"]):
                raise ValueError("Original provider row count differs")
            if item.get("valid_price_bars")!=len(bars) or item.get("price_errors")!=dict(bad):
                raise ValueError("Original source cleaning/valid row count differs")
            if bars:
                outfile=root/"normalized"/f"{code}.csv"
                if not outfile.is_file() or outfile.read_bytes()!=expected_bytes(BAR_FIELDS,bars):
                    raise ValueError("Normalized bar rows not independently replayable")
            elif "bars" in derived:
                raise ValueError("Unexpected derived normal price on no-data code")
            if "dividend" in bodies:
                actions={str(row["date"]) for row in bodies["dividend"]
                         if isinstance(row,dict) and "date" in row}
                for day in actions:dt.date.fromisoformat(day)
                if item.get("action_dates_status")!="OBSERVED_LIMITED_DIVIDEND_DATA":
                    raise ValueError("Dividend source label is inaccurate")
            elif item.get("action_dates_status")=="UNAVAILABLE_DO_NOT_TREAT_AS_CLEAR":
                actions=None
            else:
                actions=None
                if bars:raise ValueError("Missing explicit dividend QA reason")
            events=event_rows(bars,min_history=MIN_WARMUP,action_dates=actions,evaluate_from=evaluate)
            if item.get("event_count")!=len(events):
                raise ValueError("Event count differs from independently replayed prices")
            if events:
                p=root/"derived_events"/f"{code}.csv"
                if not p.is_file() or p.read_bytes()!=expected_bytes(EVENT_FIELDS,events):
                    raise ValueError("Event count/source body not independently reproducible")
            elif "events" in derived:
                raise ValueError("Unexpected nonempty derived event CSV")
            state=("SOURCE_NO_ROWS" if not bars else
                "SOURCE_INSUFFICIENT_WARMUP" if len(bars)<=MIN_WARMUP else
                "SOURCE_OBSERVED_NO_POST_WARMUP_EVENTS" if not events else
                "SOURCE_OBSERVED_EVENTS")
            if item.get("status")!=state:
                raise ValueError("Source completeness state differs")
            aggregate["source_records_observed"]+=len(bodies["price"])
            aggregate["usable_bars_observed"]+=len(bars)
            aggregate["events_observed"]+=len(events)
            aggregate["codes_with_500_prior_bars"]+=int(len(bars)>MIN_WARMUP)
            aggregate["codes_with_events"]+=int(len(events)>0)
            if state in ("SOURCE_NO_ROWS","SOURCE_INSUFFICIENT_WARMUP"):
                aggregate["missing"].append(code)
            aggregate["exit_covered"]+=int(delist is not None and len(bars)>MIN_WARMUP)
        except (ValueError,OSError,TypeError,KeyError,IndexError,OverflowError) as exc:
            errors.append(code+": "+str(exc)[:120])
    reported=manifest.get("summary",{})
    reconciled={
        "plans":len(PLAN),
        "source_records_observed":aggregate["source_records_observed"]+
            sum(x.get("price_records_returned") or 0 for x in quality if x.get("status")=="SOURCE_ERROR_REVIEW"),
        "usable_bars_observed":aggregate["usable_bars_observed"]+
            sum(x.get("valid_price_bars") or 0 for x in quality if x.get("status")=="SOURCE_ERROR_REVIEW"),
        "events_observed":aggregate["events_observed"]+
            sum(x.get("event_count") or 0 for x in quality if x.get("status")=="SOURCE_ERROR_REVIEW"),
        "codes_with_500_prior_bars":sum(x.get("valid_price_bars",0)>MIN_WARMUP for x in quality),
        "codes_with_events":sum(x.get("event_count",0)>0 for x in quality),
        "source_missing_or_error_codes":aggregate["missing"],
        "failed_request_codes":aggregate["requests_failed"],
        "retrospective_exit_leads_requested":4,
        "retrospective_exit_leads_with_usable_bars":sum(
            x.get("valid_price_bars",0)>MIN_WARMUP and
            x.get("retrospective_twse_termination_code_date") is not None for x in quality),
    }
    for key,val in reconciled.items():
        if reported.get(key)!=val:
            errors.append("Summary disagrees with observed source: "+key)
    if aggregate["codes_with_500_prior_bars"]==0:
        errors.append("No usable post-warmup observed symbol; need source remediation")
    return {
        "status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code":2 if errors else 3,"errors":errors,
        "source_successful_symbol_count":aggregate["codes_with_500_prior_bars"],
        "pending":[
            "Only EIGHT fixed preselected codes, not complete TWSE/TPEx ordinary-equity historical market universe",
            "The four retrospective termination dates are CODE leads; true issuer identity/transfer and final fill-day unverified",
            "FinMind Free is NONCOMMERCIAL only; private evidence, no commercial deployment or public raw data redistribution",
            "Missing price data is UNKNOWN, NOT no historic listing or zero volume",
            "Corporate actions only limited dividend QA; capital reductions/stock splits/halts/rights and PIT still unverified",
            "This is data availability inventory of real prices/events, NOT return efficacy or investable strategy PnL"
        ],
        "full_market_backtest_enabled":False,
        "real_market_issuer_day_pit_verified":False,
        "result_is_investable_strategy_backtest":False,
    }


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",type=Path,default=Path("diverse-issuer-source-inventory"))
    args=parser.parse_args()
    gate=replay(args.input)
    (args.input/"quality_gate.json").write_text(
        json.dumps(gate,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(gate,ensure_ascii=False))
    return gate["exit_code"]

if __name__=="__main__":
    sys.exit(main())
