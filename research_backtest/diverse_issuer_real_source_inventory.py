"""Preselected diversified TWSE historical SOURCE-COVERAGE pilot, NONCOMMERCIAL.

Eight issuer codes/eras chosen BEFORE fetching any new returns; includes four
retrospective TWSE terminated-listing code leads. NOT a historic issuer-day
census, ordinary-share identity proof, corporate-action-adjusted price study,
nor a trade simulation. Only per-symbol FinMind Free noncommercial API calls.
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import time
from pathlib import Path
from research_backtest.phase1 import (
    BAR_FIELDS, EVENT_FIELDS, fetch_finmind, normalize_bars, event_rows,
    write_csv,
)

# Frozen source-availability sample, not fit/optimized against observed returns.
# Dates are bounded BEFORE the retrospective reported TWSE terminal-listing
# effective day for 2479, 3080 and 4733; 3454 termination is 2026, after
# the requested study end in 2025. Official dates are CODE-LEVEL leads only.
PLAN = (
    ("1101","cement","2017-01-01","2025-12-31","2020-01-01",None),
    ("1216","food","2017-01-01","2025-12-31","2020-01-01",None),
    ("2882","financial","2017-01-01","2025-12-31","2020-01-01",None),
    ("2454","semiconductor","2017-01-01","2025-12-31","2020-01-01",None),
    ("3454","TWSE_expost_exit_2026","2017-01-01","2025-12-31","2020-01-01","2026-03-27"),
    ("4733","TWSE_expost_exit_2016","2008-01-01","2016-08-30","2011-01-01","2016-08-31"),
    ("3080","TWSE_expost_exit_2013","2007-01-01","2013-01-31","2009-01-01","2013-02-01"),
    ("2479","TWSE_expost_exit_2007","2004-01-01","2007-12-23","2006-01-01","2007-12-24"),
)
MAX_RECORDS_PER_SOURCE = 6000
MAX_SOURCE_BYTES = 8*1024*1024
MIN_WARMUP = 500
DATA_LICENSE = "FinMind Free: NONCOMMERCIAL per-code only"
RESEARCH_LOCKS = (
    "all_historical_market_membership_verified",
    "historical_legal_issuer_identified",
    "complete_ordinary_share_universe_verified",
    "corporate_actions_fully_adjusted",
    "trading_sessions_and_halts_verified",
    "investable_strategy_profit_verified",
    "full_2006_2025_market_backtest_enabled",
)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def canonical(records):
    if not isinstance(records,list) or len(records)>MAX_RECORDS_PER_SOURCE:
        raise ValueError("Provider response was not a bounded list")
    result=(json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")
    if len(result)>MAX_SOURCE_BYTES:
        raise ValueError("Provider result exceeds fixed limit")
    return result


def save_provider_records(folder,code,kind,rows):
    data=canonical(rows)
    relative=f"original_provider/{code}_{kind}.json"
    file=folder/relative
    file.parent.mkdir(parents=True,exist_ok=True)
    file.write_bytes(data)
    return relative,sha(data),len(data)


def run(out,*,fetch_fn=fetch_finmind,sleep_fn=time.sleep):
    out.mkdir(parents=True,exist_ok=False)
    records=[]
    statuses=[]
    for code,cohort,start,end,evaluate,termination in PLAN:
        metadata=dict(code=code,sector_cohort=cohort,start_date=start,
                      end_date=end,evaluate_from=evaluate,
                      retrospective_twse_termination_code_date=termination,
                      issuer_identity_on_historical_day_verified=False,
                      current_company_survival_proven_not_a_sampling_requirement=True,
                      dataset_permission_scope=DATA_LICENSE,
                      price_records_returned=None,valid_price_bars=0,
                      event_count=0,price_errors={},action_dates_status="NOT_REQUESTED",
                      original_source_files={},derived_source_files={})
        try:
            result=fetch_fn("TaiwanStockPrice",code,start,end,"")
            source,h,n=save_provider_records(out,code,"price",result)
            metadata["original_source_files"]["price"]={"path":source,"sha256":h,"bytes":n}
            metadata["price_records_returned"]=len(result)
            raw_examples=[]
            bars,invalid=normalize_bars(result,code,raw_examples)
            metadata["price_errors"]=dict(invalid)
            metadata["invalid_source_examples"]=raw_examples
            metadata["valid_price_bars"]=len(bars)
            if bars and (bars[0]["date"]<start or bars[-1]["date"]>end):
                raise ValueError("Provider returned out-of-request date rows")
            if termination and any(row["date"]>=termination for row in bars):
                raise ValueError("Observed bars after retrospective termination date; no issuer-ID resolution")
            if bars:
                target=out/"normalized"/f"{code}.csv"
                digest=write_csv(target,BAR_FIELDS,bars)
                metadata["derived_source_files"]["bars"]={
                    "path":f"normalized/{code}.csv","sha256":digest,"bytes":target.stat().st_size}
            actions=None
            if bars:
                try:
                    events_data=fetch_fn("TaiwanStockDividendResult",code,start,end,"")
                    source,h,n=save_provider_records(out,code,"dividend",events_data)
                    metadata["original_source_files"]["dividend"]={"path":source,"sha256":h,"bytes":n}
                    actions={str(item["date"]) for item in events_data if isinstance(item,dict) and "date" in item}
                    for d in actions:
                        dt.date.fromisoformat(d)
                    metadata["action_dates_status"]="OBSERVED_LIMITED_DIVIDEND_DATA"
                except (ValueError,RuntimeError,KeyError,TypeError) as exc:
                    metadata["action_dates_status"]="UNAVAILABLE_DO_NOT_TREAT_AS_CLEAR"
                    metadata["action_error_type"]=type(exc).__name__
            events=event_rows(bars,min_history=MIN_WARMUP,action_dates=actions,
                              evaluate_from=evaluate)
            if events:
                target=out/"derived_events"/f"{code}.csv"
                digest=write_csv(target,EVENT_FIELDS,events)
                metadata["derived_source_files"]["events"]={
                    "path":f"derived_events/{code}.csv",
                    "sha256":digest,"bytes":target.stat().st_size}
            metadata["event_count"]=len(events)
            metadata["status"]=("SOURCE_NO_ROWS" if not bars else
                "SOURCE_INSUFFICIENT_WARMUP" if len(bars)<=MIN_WARMUP else
                "SOURCE_OBSERVED_NO_POST_WARMUP_EVENTS" if not events else
                "SOURCE_OBSERVED_EVENTS")
        except (ValueError,RuntimeError,OSError,TypeError,KeyError) as exc:
            metadata["status"]="SOURCE_ERROR_REVIEW"
            metadata["error_type"]=type(exc).__name__
            metadata["error_message"]=str(exc)[:180]
        records.append(metadata)
        statuses.append(metadata["status"])
        sleep_fn(1)
    summary={
        "plans":len(PLAN),
        "source_records_observed":sum(x["price_records_returned"] or 0 for x in records),
        "usable_bars_observed":sum(x["valid_price_bars"] for x in records),
        "events_observed":sum(x["event_count"] for x in records),
        "codes_with_500_prior_bars":sum(x["valid_price_bars"]>MIN_WARMUP for x in records),
        "codes_with_events":sum(x["event_count"]>0 for x in records),
        "source_missing_or_error_codes":[x["code"] for x in records if x["status"] in
            ("SOURCE_ERROR_REVIEW","SOURCE_NO_ROWS","SOURCE_INSUFFICIENT_WARMUP")],
        "failed_request_codes":[x["code"] for x in records if x["status"]=="SOURCE_ERROR_REVIEW"],
        "retrospective_exit_leads_requested":4,
        "retrospective_exit_leads_with_usable_bars":sum(
            x["valid_price_bars"]>MIN_WARMUP and x["retrospective_twse_termination_code_date"] is not None
            for x in records),
    }
    manifest={
        "schema_version":1,"state":"DIVERSIFIED_EIGHT_CODE_HISTORICAL_SOURCE_INVENTORY_ONLY",
        "data_source":"FinMind/TaiwanStockPrice",
        "rights":DATA_LICENSE,
        "provider_raw_json_original_response_not_byte_identical_http_envelope":True,
        "data_requested_through":"one_supported_per_security_API_request",
        "provider_finmind_limits_no_whole_market_free_download":True,
        "study_plan_frozen_before_return_observations":True,
        "source_cohorts_not_random_historical_issuer_census":True,
        "official_retrospective_termination_dates_are_only_code_leads":True,
        "do_not_fill_missing_with_zero":True,
        "date_windows_preselected_2004_to_2025":True,
        "min_history":MIN_WARMUP,
        "plans":[dict(code=c,cohort=k,start=s,end=e,evaluate_from=v,
                      retrospective_exit=d) for c,k,s,e,v,d in PLAN],
        "quality":records,"summary":summary,
        **{key:False for key in RESEARCH_LOCKS},
    }
    (out/"manifest.json").write_text(
        json.dumps(manifest,ensure_ascii=False,indent=2,sort_keys=True)+"\n",
        encoding="utf-8")
    return manifest


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path("diverse-issuer-source-inventory"))
    args=parser.parse_args()
    m=run(args.out)
    print(json.dumps({"state":m["state"],"summary":m["summary"],
          "code_status":[{"code":x["code"],"status":x["status"],
                          "bars":x["valid_price_bars"],
                          "events":x["event_count"],
                          "end":x["end_date"]} for x in m["quality"]]},ensure_ascii=False))


if __name__=="__main__":
    main()
