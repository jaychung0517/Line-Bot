"""Frozen full 1900 strict-T historic volume signals: absolute gross-price audit.

Uses only TWO prior owner-private, SHA-verified derivative archives. NO new
provider data, no trading, no performance optimization, and no change to original
FinMind source, event labels, matched controls or false PIT/venue assumptions.
Cost threshold is an ILLUSTRATIVE PRICE MOVE hurdle, not execution PnL.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import statistics
from collections import Counter
from pathlib import Path

from research_backtest.historic_sixteen_outlier_robustness import (
    archive as archive_original, ZIP_SHA as ORIGINAL_PAIR_ZIP_SHA,
)
from research_backtest.historic16_pattern_saturday_source_risk import (
    SATURDAY_ZIP_SHA, SATURDAY_EVENTS, open_pinned, decode_csv, truth,
    canonical, sha,
)
from research_backtest.historic_exit_sixteen_tminus1_controls import (
    GROUPS, cluster_keep,
)

SCHEMA = "ORIGINAL_HISTORIC16_STRICT1900_ABSOLUTE_GROSS_2017_COVERAGE_V1"
HORIZONS = (1, 3, 5)
GAPS = (0, 10)
SINCE = "2017-05-15"
ILLUSTRATIVE_ROUNDTRIP_GROSS_HURDLE_PCT = 0.38
EXPECTED_FROZEN_EVENTS = 2232
EXPECTED_STRICT = 1900
EXPECTED_QA_REJECT = 314
EXPECTED_CENSORED = 18
EXPECTED_MATCHED = 538
EXPECTED_SATURDAY_EVENT_KEYS = 72
COHORTS = (
    "ALL_STRICT_SOURCE_QA",
    "ALL_STRICT_EXCLUDE_72_SATURDAY_RISK",
    "SINCE_2017_05_15_STRICT",
    "SINCE_2017_05_15_EXCLUDE_SATURDAY_RISK",
    "ALL_STRICT_WITHOUT_8PCT_EXPOST_FORWARD_PRICE_JUMP",
    "ORIGINAL_STRICT_MATCHED_WITH_CONTROL",
    "ORIGINAL_STRICT_UNMATCHED_NO_CONTROL",
)
FIELDS = (
    "cohort", "original_signal_decluster_gap_in_observed_stock_bars",
    "original_Tminus1_pattern_group", "source_horizon_Tplus_stock_rows",
    "all_frozen_event_population_n", "cohort_strict_source_events_n",
    "source_distinct_historic_stock_codes_n", "source_horizon_priced_n",
    "source_horizon_censored_n", "gross_event_mean_pct",
    "gross_event_median_pct", "gross_event_10pct_trimmed_mean_pct",
    "gross_event_positive_count", "gross_event_positive_pct",
    "gross_event_above_illustrative_cost_hurdle_n",
    "gross_event_above_illustrative_cost_hurdle_pct",
    "illustrative_roundtrip_cost_hurdle_pct",
    "gross_mean_minus_cost_hurdle_arithmetic_only_pct",
    "outcome_suppressed_due_to_n_lt_20",
    "observational_source_only_not_executable_PnL",
)
MIN_OUTCOME_REPORT_N = 20


def get_frozen(sat_blob: bytes, original_blob: bytes) -> tuple[dict,list[dict],list[dict],set]:
    original, events, pairs = archive_original(original_blob)
    (impact_blob,), manifest = open_pinned(
        sat_blob, SATURDAY_ZIP_SHA, (SATURDAY_EVENTS,), ("event_csv_sha256",)
    )
    impact = decode_csv(impact_blob)
    keys = {(r["stock_id"], r["event_day"]) for r in events}
    impact_keys = {(r["stock_id"], r["original_frozen_event_T"]) for r in impact}
    if (len(events) != EXPECTED_FROZEN_EVENTS
        or len(impact) != EXPECTED_FROZEN_EVENTS
        or len(impact_keys) != EXPECTED_FROZEN_EVENTS
        or keys != impact_keys
        or manifest.get("count_summary",{}).get(
            "total_distinct_original_events_with_shift_or_weekend_anchor"
        ) != EXPECTED_SATURDAY_EVENT_KEYS):
        raise ValueError("Original frozen 2232 event identity/calendar source anchor changed")
    risk=set()
    for r in impact:
        if (truth(r["historical_venue_session_officially_verified"])
            or truth(r["issuer_PIT_legality_and_order_fills_verified"])
            or not truth(r["no_source_prices_or_PnL_computed"])):
            raise ValueError("Cannot promote source-only Saturday risk to venue/trading certification")
        anchor=truth(r["T_on_original_source_observed_non_XTAI_saturday"])
        shift=truth(r["any_candidate_horizon_date_changes"])
        if anchor and shift:
            raise ValueError("Weekend anchor and horizon-shift double counted")
        if anchor or shift:
            risk.add((r["stock_id"],r["original_frozen_event_T"]))
    if len(risk) != EXPECTED_SATURDAY_EVENT_KEYS:
        raise ValueError("72 original Saturday-exposed event T keys changed")
    strict=[r for r in events if r["strict_forward_source_qa_pass"]=="True"]
    bad=[r for r in events if r["source_qa_pass"]=="False"]
    censored=[r for r in events if
              r["source_qa_pass"]=="True" and r["strict_forward_source_qa_pass"]=="False"]
    if (len(strict),len(bad),len(censored)) != (
        EXPECTED_STRICT,EXPECTED_QA_REJECT,EXPECTED_CENSORED
    ):
        raise ValueError("Original 2232 source strict QA/bad/censored counts drift")
    for r in strict:
        if (r["source_qa_pass"]!="True" or r["forward10_observed"]!="True"
            or any(r[f"event_tplus{h}_gross"] in (None,"") for h in HORIZONS)):
            raise ValueError("Strict source row missing original future-price observation")
        for g in GROUPS[1:]:
            if r[g] not in ("True","False"):
                raise ValueError("Invalid previously frozen T-1 pattern label")
    matched={(r["stock_id"],r["event_day"]) for r in pairs
             if r["group"]=="ALL_EVENTS" and r["match_status"]=="MATCHED"}
    if (len(matched)!=EXPECTED_MATCHED or
        any((r["stock_id"],r["event_day"]) not in keys for r in pairs)):
        raise ValueError("Previous QA-matched original event controls changed")
    if sum((r["stock_id"],r["event_day"]) in matched for r in strict)!=EXPECTED_MATCHED:
        raise ValueError("Matched events not present in 1900 strictly qualified source events")
    original_summary=original.get("summary",{})
    if (original_summary.get("original_events")!=EXPECTED_FROZEN_EVENTS
        or original_summary.get("source_strict_qa_events")!=EXPECTED_STRICT
        or original_summary.get("source_qa_excluded")!=EXPECTED_QA_REJECT
        or original_summary.get("forward_censored_or_invalid")!=EXPECTED_CENSORED
        or original_summary.get("groups",{}).get("gap0|ALL_EVENTS",{}).get("matched_pairs")!=EXPECTED_MATCHED):
        raise ValueError("Original research summary and source denominator drift")
    return original,events,pairs,risk


def is_in_cohort(event:dict, cohort:str, risk:set, matched:set) -> bool:
    if event["strict_forward_source_qa_pass"]!="True":
        return False
    k=(event["stock_id"],event["event_day"])
    if cohort=="ALL_STRICT_SOURCE_QA":
        return True
    if cohort=="ALL_STRICT_EXCLUDE_72_SATURDAY_RISK":
        return k not in risk
    if cohort=="SINCE_2017_05_15_STRICT":
        return event["event_day"]>=SINCE
    if cohort=="SINCE_2017_05_15_EXCLUDE_SATURDAY_RISK":
        return event["event_day"]>=SINCE and k not in risk
    if cohort=="ALL_STRICT_WITHOUT_8PCT_EXPOST_FORWARD_PRICE_JUMP":
        return event["forward_price_jump_8pct_flag"]=="False"
    if cohort=="ORIGINAL_STRICT_MATCHED_WITH_CONTROL":
        return k in matched
    if cohort=="ORIGINAL_STRICT_UNMATCHED_NO_CONTROL":
        return k not in matched
    raise ValueError("Unknown registered descriptive source cohort")


def gross_metrics(rows:list[dict],h:int)->dict:
    vals=[]
    for r in rows:
        try:
            x=float(r[f"event_tplus{h}_gross"])*100
        except (ValueError,TypeError,KeyError) as exc:
            raise ValueError("Missing original source gross observation in strict QA rows") from exc
        if not math.isfinite(x) or x <= -100 or x > 100000:
            raise ValueError("Nonfinite/out of bounds original source gross observed price response")
        vals.append(x)
    n=len(vals)
    # Small overlapping pattern groups are not individually published; this is
    # about aggregate source population, not private ticker/event attribution.
    if n < MIN_OUTCOME_REPORT_N:
        return dict(
            source_horizon_priced_n=n,source_horizon_censored_n=0,
            gross_event_mean_pct=None,gross_event_median_pct=None,
            gross_event_10pct_trimmed_mean_pct=None,
            gross_event_positive_count=None,gross_event_positive_pct=None,
            gross_event_above_illustrative_cost_hurdle_n=None,
            gross_event_above_illustrative_cost_hurdle_pct=None,
            illustrative_roundtrip_cost_hurdle_pct=ILLUSTRATIVE_ROUNDTRIP_GROSS_HURDLE_PCT,
            gross_mean_minus_cost_hurdle_arithmetic_only_pct=None,
            outcome_suppressed_due_to_n_lt_20=True,
        )
    trimmed=sorted(vals)
    cut=int(n*.1)
    trimmed=trimmed[cut:n-cut]
    mean=statistics.mean(vals)
    positive=sum(x>0 for x in vals)
    higher=sum(x>ILLUSTRATIVE_ROUNDTRIP_GROSS_HURDLE_PCT for x in vals)
    return dict(
        source_horizon_priced_n=n,source_horizon_censored_n=0,
        gross_event_mean_pct=round(mean,6),
        gross_event_median_pct=round(statistics.median(vals),6),
        gross_event_10pct_trimmed_mean_pct=round(statistics.mean(trimmed),6),
        gross_event_positive_count=positive,
        gross_event_positive_pct=round(100*positive/n,6),
        gross_event_above_illustrative_cost_hurdle_n=higher,
        gross_event_above_illustrative_cost_hurdle_pct=round(100*higher/n,6),
        illustrative_roundtrip_cost_hurdle_pct=ILLUSTRATIVE_ROUNDTRIP_GROSS_HURDLE_PCT,
        gross_mean_minus_cost_hurdle_arithmetic_only_pct=round(
            mean-ILLUSTRATIVE_ROUNDTRIP_GROSS_HURDLE_PCT,6
        ),
        outcome_suppressed_due_to_n_lt_20=False,
    )


def aggregate(events:list[dict],pairs:list[dict],risk:set)->list[dict]:
    matched={(r["stock_id"],r["event_day"]) for r in pairs
             if r["group"]=="ALL_EVENTS" and r["match_status"]=="MATCHED"}
    keep10=cluster_keep(events,10)  # from ALL original 2232 signal T's, pre-outcome.
    out=[]
    for cohort in COHORTS:
        raw=[r for r in events if is_in_cohort(r,cohort,risk,matched)]
        for gap in GAPS:
            subgroup=[r for r in raw if gap==0 or (r["stock_id"],r["event_day"]) in keep10]
            for group in GROUPS:
                candidate=[r for r in subgroup if group=="ALL_EVENTS" or r[group]=="True"]
                for h in HORIZONS:
                    out.append({
                        "cohort":cohort,
                        "original_signal_decluster_gap_in_observed_stock_bars":gap,
                        "original_Tminus1_pattern_group":group,
                        "source_horizon_Tplus_stock_rows":h,
                        "all_frozen_event_population_n":EXPECTED_FROZEN_EVENTS,
                        "cohort_strict_source_events_n":len(candidate),
                        "source_distinct_historic_stock_codes_n":len({r["stock_id"] for r in candidate}),
                        **gross_metrics(candidate,h),
                        "observational_source_only_not_executable_PnL":True,
                    })
    if len(out)!=len(COHORTS)*len(GAPS)*len(GROUPS)*len(HORIZONS):
        raise ValueError("Expected all cohort×gap×original Tminus1 group×horizon cells")
    index={(r["cohort"],r["original_signal_decluster_gap_in_observed_stock_bars"],
            r["original_Tminus1_pattern_group"],r["source_horizon_Tplus_stock_rows"]):r
           for r in out}
    def n(c,g=0):
        return index[(c,g,"ALL_EVENTS",1)]["cohort_strict_source_events_n"]
    if (n("ALL_STRICT_SOURCE_QA")!=1900
        or n("ALL_STRICT_EXCLUDE_72_SATURDAY_RISK")!=1838
        or n("SINCE_2017_05_15_STRICT")!=578
        or n("SINCE_2017_05_15_EXCLUDE_SATURDAY_RISK")!=566
        or n("ALL_STRICT_WITHOUT_8PCT_EXPOST_FORWARD_PRICE_JUMP")!=1712
        or n("ORIGINAL_STRICT_MATCHED_WITH_CONTROL")!=538
        or n("ORIGINAL_STRICT_UNMATCHED_NO_CONTROL")!=1362
        or n("ALL_STRICT_SOURCE_QA",10)!=830
        or n("ALL_STRICT_EXCLUDE_72_SATURDAY_RISK",10)!=799
        or n("SINCE_2017_05_15_STRICT",10)!=259):
        raise ValueError("Original 1900 source event/coverage population drift")
    if index[("SINCE_2017_05_15_STRICT",0,"ALL_EVENTS",1)]["source_distinct_historic_stock_codes_n"]!=7:
        raise ValueError("Original 2017+ source ticker coverage unexpectedly changed")
    return out


def csv_bytes(rows:list[dict])->bytes:
    f=io.StringIO(newline="")
    writer=csv.DictWriter(f,fieldnames=FIELDS,lineterminator="\n")
    writer.writeheader()
    for r in rows:
        if set(r)!=set(FIELDS):
            raise ValueError("Unexpected original ticker/date/individual outcome leaked into output")
        writer.writerow({k:"" if r[k] is None else r[k] for k in FIELDS})
    return f.getvalue().encode("utf-8")


def results(sat_blob:bytes,original_blob:bytes)->dict[str,bytes]:
    original,events,pairs,risk=get_frozen(sat_blob,original_blob)
    rows=aggregate(events,pairs,risk)
    report=csv_bytes(rows)
    manifest={
        "schema":SCHEMA,"original_private_paired_archive_sha256":ORIGINAL_PAIR_ZIP_SHA,
        "original_private_saturday_archive_sha256":SATURDAY_ZIP_SHA,
        "original_red_2x_event_T_count":2232,
        "strict_source_QA_events":1900,"source_QA_rejected":314,
        "forward_10_source_row_censored":18,
        "matched_prior_control_events":538,
        "qualified_without_previous_controls":1362,
        "qualified_2017_05_15_onward_events":578,
        "qualified_2017_onward_distinct_source_symbols":7,
        "qualified_all_years_distinct_source_symbols":15,
        "candidate_source_date_last_year":2023,
        "all_original_23_Saturday_sensitive_events":72,
        "strict_without_known_Saturday_exposure":1838,
        "strict_decluster_gap10":830,
        "nonoverlapping_original_Tminus1_groups":False,
        "source_QUALITY_exclusion_is_expost_and_NOT_signal_feature":True,
        "source_history_NOT_suitable_as_full_market_2017_to_2026":True,
        "fixed_source_horizons":[1,3,5],
        "fixed_original_signal_cluster_gaps":[0,10],
        "after_fees_returns_or_actual_executable_pnl_calculated":False,
        "illustrative_roundtrip_cost_hurdle_pct":ILLUSTRATIVE_ROUNDTRIP_GROSS_HURDLE_PCT,
        "cost_hurdle_means_gross_price_move_above_threshold_NOT_trade_win_rate":True,
        "no_new_market_data_source_HTTP_requests":True,
        "all_original_issuer_PIT_corporate_action_calendar_fills_not_verified":True,
        "seven_Tminus1_pattern_labels_are_original_frozen":True,
        "no_event_dates_or_original_private_quotes_or_per_symbol_returns_exported":True,
        "small_sample_pattern_outcomes_suppressed_under_20":True,
        "aggregate_csv_rows":len(rows),
        "aggregate_csv_sha256":sha(report),"aggregate_csv_bytes":len(report),
    }
    return {
        "historic16_all1900_absolute_gross_2017_coverage_AGGREGATE.csv":report,
        "manifest.json":canonical(manifest),
        "quality_gate.json":canonical({
            "status":"STOP_REVIEW_REQUIRED",
            "original_source_archive_and_saturday_SHA_verified":True,
            "all_2232_original_signals_and_1900_strict_QA_reconciled":True,
            "trading_cost_threshold_is_illustrative_not_actual_executable_pnl":True,
            "no_2017_2026_full_market_backtest_or_causal_pattern_efficacy":True,
            "source_legal_rights_PIT_corporate_actions_sessions_fills": "NOT_VERIFIED",
        }),
    }


def main()->None:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-zip",required=True,type=Path)
    p.add_argument("--saturday-zip",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    files=results(a.saturday_zip.read_bytes(),a.original_zip.read_bytes())
    if a.verify:
        for name,blob in files.items():
            target=a.out/name
            if target.is_symlink() or not target.is_file() or target.read_bytes()!=blob:
                raise ValueError("Original full-signal gross source independent replay mismatched: "+name)
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for name,blob in files.items():
            (a.out/name).write_bytes(blob)
    rows=decode_csv(files["historic16_all1900_absolute_gross_2017_coverage_AGGREGATE.csv"])
    overall=[r for r in rows if r["original_Tminus1_pattern_group"]=="ALL_EVENTS"
             and r["original_signal_decluster_gap_in_observed_stock_bars"]=="0"]
    print(json.dumps({
        "status":"STOP_REVIEW_REQUIRED",
        "genuine_original_events":2232,
        "strict_source_population":1900,
        "post_2017_strict_population":578,
        "post_2017_distinct_codes":7,
        "original_matched":538,
        "original_unmatched":1362,
        "source_price_summary_by_cohort_and_horizon":{
            r["cohort"]+"_Tplus"+r["source_horizon_Tplus_stock_rows"]:{
                "n":r["source_horizon_priced_n"],
                "gross_mean_pct":r["gross_event_mean_pct"],
                "gross_positive_pct":r["gross_event_positive_pct"],
                "gross_above_illustrative_cost_hurdle_pct":r[
                    "gross_event_above_illustrative_cost_hurdle_pct"],
            } for r in overall
        },
        "real_executable_after_cost_issuer_PIT_OOS_PnL":False,
        "verification":a.verify
    },ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
