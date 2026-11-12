"""No-market-HTTP 2,232 original RED+2x event T+1/3/5 date sensitivity.

Compare an Apache-licensed COMMUNITY XTAI candidate session list against
the same candidate list with 23 source-observed Saturday dates inserted.
This NEVER promotes any candidate day to OFFICIAL venue session and NEVER
calculates prices, fills, returns, signal efficacy or portfolio profit.

Original 16 code FinMind Free NONCOMMERCIAL ZIP and prior XTAI mismatch
original derived ZIP are outer SHA-pinned and all source member hashes are
independently checked. The result is a PRIVATE 2,232 event-date ledger
and a priority list for obtaining independent day/venue official proofs.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from research_backtest import xtai_unofficial_historic_saturday_source_disagreement as parent

EXPECTED_MISMATCH_ZIP = "5ce13f30ac8b3f737b9bb79ec3553072bada7ead246e718b4752fbff16c6ca7c"
MISMATCH_FILE = "23_historic_source_observed_non_XTAI_saturdays_PRIVATE.csv"
HORIZONS = (1, 3, 5)
SCHEMA = "UNOFFICIAL_XTAI_23_SATURDAY_2232_SOURCE_SIGNAL_HORIZON_SENSITIVITY_ONLY"
PROVENANCE_2018_PDF = "https://www.twse.com.tw/staticFiles/product/publication/0001002657.pdf"
PROVENANCE_2018_NEWS = "https://www.cna.com.tw/news/firstnews/201812220236.aspx"
PROVENANCE_2006_REPRODUCTION = "https://www.lawtw.com/archives/351124"
FIELDS = (
    "stock_id", "original_frozen_event_T", "T_on_original_source_observed_non_XTAI_saturday",
    "reference_T_in_XTAI_candidate_set",
    "candidate_Tplus1_original_XTAI", "candidate_Tplus1_with_23_source_saturdays",
    "candidate_Tplus1_date_changes", "candidate_Tplus3_original_XTAI",
    "candidate_Tplus3_with_23_source_saturdays",
    "candidate_Tplus3_date_changes", "candidate_Tplus5_original_XTAI",
    "candidate_Tplus5_with_23_source_saturdays", "candidate_Tplus5_date_changes",
    "any_candidate_horizon_date_changes",
    "historical_venue_session_officially_verified",
    "issuer_PIT_legality_and_order_fills_verified",
    "no_source_prices_or_PnL_computed",
)
DAY_FIELDS=(
    "source_observed_saturday","original_source_code_episode_rows",
    "original_positive_volume_and_valid_OHLCV_episode_rows",
    "impacted_unique_event_T_before_saturday_any_H",
    "impacted_Tplus1_event_H_cases","impacted_Tplus3_event_H_cases",
    "impacted_Tplus5_event_H_cases",
    "original_event_T_ON_this_saturday",
    "independent_source_evidence_tier",
    "TWSE_historical_venue_open_primary_certification_admitted",
    "TPEX_historical_venue_open_primary_certification_admitted",
    "PIT_issuer_execution_certified",
)
EXPECTED_COUNTS = {
    "original_2232_event_Ts": 2232,
    "original_event_T_on_23_disputed_saturdays": 12,
    "original_event_T_distinct_disputed_saturday_dates": 9,
    "horizon_1_shifted_event_T_count": 12,
    "horizon_3_shifted_event_T_count": 41,
    "horizon_5_shifted_event_T_count": 60,
    "any_horizon_shifted_unique_event_T_count": 60,
    "total_distinct_original_events_with_shift_or_weekend_anchor": 72,
    "original_23_saturday_stock_day_rows": 140,
    "original_23_saturday_source_rows_with_positive_volume_and_prices": 138,
}

def sha(b:bytes)->str:
    return hashlib.sha256(b).hexdigest()

def canon(obj)->bytes:
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,
                       separators=(",",":"))+"\n").encode("utf8")

def csv_blob(cols,rows)->bytes:
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=cols,extrasaction="raise",lineterminator="\n")
    w.writeheader();w.writerows(rows)
    return f.getvalue().encode("utf8")

def original_2232_frozen_events(price_archive:bytes)->tuple[dict,list[tuple[str,date]],dict]:
    original=parent.archive(price_archive,parent.PRICE_SHA)
    source_dates=parent.original_raw_dates(price_archive)
    manifest=json.loads(original["manifest.json"])
    if (manifest["summary"]["red_2x_signal_days_after_500_bars"]!=2232
        or len(source_dates)!=16):
        raise ValueError("Frozen 16-code source event denominator unexpectedly changed")
    events=[];raw_by_day=defaultdict(list)
    seen=set()
    for q in manifest["quality"]:
        code=q["stock_id"]
        days=set(source_dates[code])
        raw=json.loads(parent.inner(original,q["provider_source"]))
        for r in raw:
            d=date.fromisoformat(r["date"])
            if d in days:
                raw_by_day[d].append((code,r))
        if q["events_red_2x_after_500_bars"]==0:
            if q["derived_events"] is not None:
                raise ValueError("Unexpected frozen events for no-event issuer")
            continue
        contents=parent.inner(original,q["derived_events"]).decode("utf8")
        rows=list(csv.DictReader(io.StringIO(contents)))
        if len(rows)!=q["events_red_2x_after_500_bars"]:
            raise ValueError("Original source event file count drifted")
        for r in rows:
            key=(r["stock_id"],date.fromisoformat(r["date"]))
            if key[0]!=code or key[1] not in days or key in seen:
                raise ValueError("Frozen source event duplicate, wrong code or date absent")
            seen.add(key);events.append(key)
    if len(events)!=2232 or len(set(events))!=2232:
        raise ValueError("Expected 2232 original source red-K 2x events")
    return source_dates,sorted(events),raw_by_day

def previous_mismatch_dates(prior_archive:bytes,source_dates:dict)->list[dict]:
    parentzip=parent.archive(prior_archive,EXPECTED_MISMATCH_ZIP)
    m=json.loads(parentzip["manifest.json"])
    if (m["state"]!="UNOFFICIAL_XTAI_REFERENCE_HISTORICAL_SATURDAY_MISMATCH_QA_ONLY"
        or m["original_private_16_provider_price_zip_sha256"]!=parent.PRICE_SHA
        or m["unique_private_source_days_not_in_XTAI_candidate"]!=23
        or m["private_source_stock_episode_days_not_in_candidate"]!=140):
        raise ValueError("Prior original 23 Saturday study declared denominator mismatch")
    raw=parentzip[MISMATCH_FILE]
    if sha(raw)!=m["conflicts_csv_sha256"] or len(raw)!=m["conflicts_csv_bytes"]:
        raise ValueError("Previous 23 Saturday source row summary SHA mismatch")
    rows=list(csv.DictReader(io.StringIO(raw.decode("utf8"))))
    if len(rows)!=23 or len({x["date"] for x in rows})!=23:
        raise ValueError("Previous 23 original Saturday case list drift")
    for row in rows:
        d=date.fromisoformat(row["date"])
        codes=set(row["source_code_episode_ids"].split("|"))
        actual={code for code,days in source_dates.items() if d in days}
        if (d.weekday()!=5 or codes!=actual
            or int(row["source_stock_code_episode_count"])!=len(actual)
            or row["xtai_candidate_classification"]!="XTAI_SAYS_CLOSED_BUT_PRIVATE_RAW_STOCK_DAY_OBSERVED"
            or row["independent_official_historical_venue_open_verified"]!="False"):
            raise ValueError("Previous original 23 source date/venue claims have drifted")
    return rows

def asof_evidence_tier(day:str)->str:
    if day in ("2018-03-31","2018-12-22"):
        return "TWSE_ORIGINAL_YEAR_CALENDAR_WORKDAY_PLUS_CNA_REAL_TRADING_SECONDARY_NOT_ADMITTED_TO_SESSION_GATE"
    if day=="2006-10-14":
        return "THIRD_PARTY_REPRODUCTION_OF_REGULATOR_REAL_TRADING_NOT_ORIGINAL_ADMITTED"
    return "PRIVATE_PROVIDER_RAW_PLUS_COMMUNITY_CALENDAR_DISAGREEMENT_ONLY"

def result(price_zip:bytes,mismatch_zip:bytes)->dict[str,bytes]:
    sources,events,raw=original_2232_frozen_events(price_zip)
    misrows=previous_mismatch_dates(mismatch_zip,sources)
    dates=sorted(date.fromisoformat(r["date"]) for r in misrows)
    misset=set(dates)
    candidate,base_days=parent.candidate_calendar() # pinned exchange_calendars=4.13.1
    if any(d in base_days for d in dates):
        raise ValueError("Prior study disagrees with frozen candidate day list")
    base=sorted(base_days)
    augmented=sorted(base_days|misset) # CANDIDATE WITH SOURCE OBSERVATIONS, NOT OFFICIAL
    if (len(base),len(augmented))!=(4900,4923):
        raise ValueError("Community candidate day denominator changed")
    eventrows=[];by_h={h:set() for h in HORIZONS};anchors=set()
    impacted_day=defaultdict(lambda:{"unique_events":set(),
                                   "horizon":{h:0 for h in HORIZONS}})
    for code,t in events:
        key=(code,t)
        anchor=t in misset
        if anchor:anchors.add(key)
        if t not in base_days and not anchor:
            raise ValueError("Frozen original event T missing from candidate and known Saturday list")
        record={
            "stock_id":code,"original_frozen_event_T":t.isoformat(),
            "T_on_original_source_observed_non_XTAI_saturday":anchor,
            "reference_T_in_XTAI_candidate_set":t in base_days,
            "historical_venue_session_officially_verified":False,
            "issuer_PIT_legality_and_order_fills_verified":False,
            "no_source_prices_or_PnL_computed":True,
        }
        anyshift=False
        for h in HORIZONS:
            idx=bisect.bisect_right(augmented,t)
            extended=augmented[idx+h-1] if idx+h<=len(augmented) else None
            if t in base_days:
                orig_idx=bisect.bisect_right(base,t)
                base_target=base[orig_idx+h-1] if orig_idx+h<=len(base) else None
            else:
                base_target=None # Cannot COUNT from invalid original T
            diff=(base_target is not None and extended is not None and base_target!=extended)
            record["candidate_Tplus"+str(h)+"_original_XTAI"]=base_target.isoformat() if base_target else ""
            record["candidate_Tplus"+str(h)+"_with_23_source_saturdays"]=extended.isoformat() if extended else ""
            record["candidate_Tplus"+str(h)+"_date_changes"]=diff
            if diff:
                by_h[h].add(key);anyshift=True
                for d in dates:
                    if t<d<=base_target:
                        impacted_day[d]["unique_events"].add(key)
                        impacted_day[d]["horizon"][h]+=1
        record["any_candidate_horizon_date_changes"]=anyshift
        eventrows.append(record)
    allshift=set.union(*by_h.values())
    if allshift&anchors:
        raise ValueError("Reference-invalid original T anchors should be separately classified")
    ranked=[]
    positive_total=0
    for prev in misrows:
        d=date.fromisoformat(prev["date"])
        observed=raw[d]
        positive=sum(
            float(r.get("Trading_Volume",0))>0 and
            all(float(r.get(k,0))>0 for k in ("open","max","min","close"))
            for _,r in observed
        )
        positive_total+=positive
        counts=impacted_day[d]
        ranked.append({
            "source_observed_saturday":d.isoformat(),
            "original_source_code_episode_rows":len(observed),
            "original_positive_volume_and_valid_OHLCV_episode_rows":positive,
            "impacted_unique_event_T_before_saturday_any_H":len(counts["unique_events"]),
            **{"impacted_Tplus"+str(h)+"_event_H_cases":counts["horizon"][h]
               for h in HORIZONS},
            "original_event_T_ON_this_saturday":sum(t==d for _,t in anchors),
            "independent_source_evidence_tier":asof_evidence_tier(d.isoformat()),
            "TWSE_historical_venue_open_primary_certification_admitted":False,
            "TPEX_historical_venue_open_primary_certification_admitted":False,
            "PIT_issuer_execution_certified":False,
        })
    ranked.sort(key=lambda r:(
        -r["impacted_unique_event_T_before_saturday_any_H"],
        -r["original_event_T_ON_this_saturday"],
        r["source_observed_saturday"]))
    summary={
        "original_2232_event_Ts":len(events),
        "original_event_T_on_23_disputed_saturdays":len(anchors),
        "original_event_T_distinct_disputed_saturday_dates":len({t for _,t in anchors}),
        **{"horizon_"+str(h)+"_shifted_event_T_count":len(by_h[h]) for h in HORIZONS},
        "any_horizon_shifted_unique_event_T_count":len(allshift),
        "total_distinct_original_events_with_shift_or_weekend_anchor":len(allshift|anchors),
        "original_23_saturday_stock_day_rows":sum(len(raw[date.fromisoformat(r["date"])]) for r in misrows),
        "original_23_saturday_source_rows_with_positive_volume_and_prices":positive_total,
    }
    if summary!=EXPECTED_COUNTS:
        raise ValueError("Source-original frozen event candidate horizon sensitivity drift: "+str(summary))
    eventcsv=csv_blob(FIELDS,eventrows)
    prioritycsv=csv_blob(DAY_FIELDS,ranked)
    manifest={
        "schema":SCHEMA,"version":1,
        "original_private_16_code_source_zip_sha256":parent.PRICE_SHA,
        "previous_XTAI_original_23_saturday_audit_zip_sha256":EXPECTED_MISMATCH_ZIP,
        "original_16_historic_source_volume_events_unchanged":2232,
        "candidate_2006_2025_XTAI_community_days":len(base),
        "candidate_only_with_23_SOURCE_observed_saturdays":len(augmented),
        "source_disagreement_not_independent_exchange_calendar":True,
        "actual_TWSE_and_TPEX_2006_2025_daily_OPEN_CLOSED_PIT_verified":False,
        "actual_order_execution_costs_corporate_actions_OOS_net_PnL_verified":False,
        "no_original_event_reselection_or_future_quality_filtering":True,
        "no_new_FinMind_TWSE_TPEX_market_requests":True,
        "independent_first_party_2018_trading_day_evidence_not_original_SHA_archived":True,
        "2018_official_TWSE_annual_makeup_workday_calendar_original_URL":PROVENANCE_2018_PDF,
        "2018_second_independent_CNA_actual_trading_URL":PROVENANCE_2018_NEWS,
        "2006_regulator_original_not_authenticated_reproduction_URL":PROVENANCE_2006_REPRODUCTION,
        "original_FinMind_Free_source_PRIVATE_NONCOMMERCIAL":True,
        "count_summary":summary,
        "date_priority_order":[r["source_observed_saturday"] for r in ranked],
        "event_csv_sha256":sha(eventcsv),"event_csv_bytes":len(eventcsv),
        "ranked_date_csv_sha256":sha(prioritycsv),"ranked_date_csv_bytes":len(prioritycsv),
    }
    return {
        "original_2232_event_Tplus1_3_5_candidate_date_impact_PRIVATE.csv":eventcsv,
        "23_original_saturday_date_official_evidence_priority_PRIVATE.csv":prioritycsv,
        "manifest.json":canon(manifest),
        "quality_gate.json":canon({
            "status":"STOP_REVIEW_REQUIRED",
            "hypothetical_XTAI_plus_23_saturdays_NOT_an_official_calendar":True,
            "no_unverified_TWSE_TPEX_session_eligible_for_trade_or_returns":True,
            "no_retroactive_signal_filter_or_event_denominator_change":True,
            "no_actual_2006_2025_full_market_aftercost_OOS_backtest":True,
        }),
    }

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original-private-16-source-zip",required=True,type=Path)
    p.add_argument("--previous-23-saturday-audit-zip",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    outputs=result(a.original_private_16_source_zip.read_bytes(),
                   a.previous_23_saturday_audit_zip.read_bytes())
    if a.verify:
        for path,raw in outputs.items():
            f=a.out/path
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=raw:
                raise ValueError("Independent frozen original 2232 event horizon source bytes differ")
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for path,raw in outputs.items(): (a.out/path).write_bytes(raw)
    m=json.loads(outputs["manifest.json"])
    print(json.dumps({
        "status":"STOP_REVIEW_REQUIRED",
        "counts":m["count_summary"],
        "candidate_TWSE_TPEX_full_2006_2025_venue_certified":False,
        "actual_broker_trades_simulated":0,
        "verified":a.verify,
    },sort_keys=True,ensure_ascii=False))

if __name__=="__main__":
    main()
