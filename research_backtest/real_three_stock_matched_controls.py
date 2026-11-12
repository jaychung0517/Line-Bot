"""Strict same-symbol/year/pattern matched red-candle controls on REAL archives.

NOT a causal experiment, investment strategy, statistical significance, or
a market-wide backtest. Ex post control selection may use dates after the
signal; no outcomes used for matching. No market HTTP or raw provider export.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import math
import statistics
from pathlib import Path

from research_backtest.phase1 import BAR_FIELDS
from research_backtest.real_three_stock_event_study import (
    BLOCKED as PILOT_GATES,
    COST_FRACTION,
    EVALUATE_FROM,
    HORIZONS,
    PATTERNS,
    PINNED,
    TICKERS,
    checked_file,
    classify_pre_volume,
    compute as recompute_pilot,
)

PREVIOUS_SOURCE_RUN = 43159467288
PREVIOUS_PILOT_RUN = 43161453050
EXPOSURE = 10  # excluded controls within +/- 10 observed stock bars of any T volume event
WINDOW = 63  # max abs distance in observed stock bars, same ticker and calendar year
EXPECTED_SPIKES = 192
GROUPS = ("ALL_EVENTS",) + PATTERNS
SAFETY = ("historical_universe_verified", "corporate_actions_adjusted",
          "causal_pattern_effect_verified", "trade_fill_verified",
          "matched_controls_pit_verified", "full_market_backtest_enabled",
          "investable_strategy_pnl_verified")
OUTPUT_FIELDS = (
    "group", "stock_id", "spike_day", "spike_features_asof", "event_action_qa",
    "pair_status", "nonspike_control_day", "distance_stock_bars",
    "same_stock_and_year", "same_pre_volume_pattern", "control_is_red_nonspike",
    "control_no_other_spike_within_10_bars",
    *(f"spike_h{h}_gross" for h in HORIZONS),
    *(f"control_h{h}_gross" for h in HORIZONS),
    *(f"paired_h{h}_gross_difference" for h in HORIZONS),
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_price_history(source: Path) -> dict[str, list[dict]]:
    """Source pinning is independent of the previous event CSV."""
    output = {}
    for code in TICKERS:
        raw = checked_file(source, "raw/" + code + ".csv", PINNED["raw/" + code + ".csv"])
        with io.StringIO(raw.decode("utf-8"), newline="") as stream:
            reader = csv.DictReader(stream)
            if tuple(reader.fieldnames or ()) != BAR_FIELDS:
                raise ValueError("Official provider bar column schema changed")
            data = []
            last = ""
            for row in reader:
                day = row["date"]
                dt.date.fromisoformat(day)
                if day <= last or row["stock_id"] != code:
                    raise ValueError("Unsorted source dates / wrong ticker")
                last = day
                values = {x: float(row[x]) for x in (
                    "open", "high", "low", "close", "volume_shares", "turnover_twd")}
                o, h, l, c, v, turnover = (values[x] for x in (
                    "open", "high", "low", "close", "volume_shares", "turnover_twd"))
                if (not all(math.isfinite(z) for z in values.values())
                    or min(o,h,l,c) <= 0 or v < 0 or turnover < 0
                    or h < max(o,l,c) or l > min(o,h,c)):
                    raise ValueError("Bad original historical OHLCV")
                data.append({**row, **values})
        output[code] = data
    return output


def gross(bars: list[dict], i: int, horizon: int):
    if i+horizon >= len(bars):
        return None
    return bars[i+horizon]["close"] / bars[i+1]["open"] - 1


def controls_for_stock(bars: list[dict], spike_indices: set[int]):
    """T is red, no volume spike, ≥10 stock-bars away from ANY known spike."""
    candidates=[]
    for i in range(500, len(bars)-max(HORIZONS)):
        t=bars[i]
        if (t["date"] < EVALUATE_FROM or t["close"] <= t["open"]
            or i in spike_indices or
            any(abs(i-j) <= EXPOSURE for j in spike_indices)):
            continue
        previous=bars[:i]
        volume=t["volume_shares"]
        d=(previous[-1]["volume_shares"],
           sum(z["volume_shares"] for z in previous[-5:])/5,
           sum(z["volume_shares"] for z in previous[-60:])/60)
        if any(x>0 and volume>=2*x for x in d):
            raise ValueError("Contaminated nonspike control: hidden T-close event")
        candidates.append((i, classify_pre_volume(previous)))
    return candidates


def pair_group(group, events, bars, control_candidates, index):
    """Greedy closest-date, no control reuse WITHIN each named pattern."""
    used=set()
    matched=[]
    for e in sorted(events, key=lambda x:(x["stock_id"],x["date"])):
        if group!="ALL_EVENTS" and not e[group]:
            continue
        code=e["stock_id"]
        sequence=bars[code]
        i=index[code][e["date"]]
        record={
            "group":group,"stock_id":code,"spike_day":e["date"],
            "spike_features_asof":e["features_asof"],
            "event_action_qa":e["archived_event_action_risk"],
            "pair_status":"", "nonspike_control_day":"",
            "distance_stock_bars":None,"same_stock_and_year":False,
            "same_pre_volume_pattern":False,"control_is_red_nonspike":False,
            "control_no_other_spike_within_10_bars":False,
        }
        if i+3 >= len(sequence):
            record["pair_status"]="EVENT_T3_RIGHT_CENSORED"
        else:
            choices=[j for j, features in control_candidates[code]
                if abs(i-j) <= WINDOW
                and sequence[j]["date"][:4] == e["date"][:4]
                and (code,j) not in used
                and (group=="ALL_EVENTS" or features[group])]
            if not choices:
                record["pair_status"]="NO_MATCHING_CONTROL"
            else:
                j=min(choices, key=lambda k:(abs(k-i),k))
                used.add((code,j))
                record.update(
                    pair_status="MATCHED",
                    nonspike_control_day=sequence[j]["date"],
                    distance_stock_bars=abs(j-i),
                    same_stock_and_year=True,
                    same_pre_volume_pattern=True,
                    control_is_red_nonspike=True,
                    control_no_other_spike_within_10_bars=True,
                )
        for h in HORIZONS:
            eventgross=gross(sequence,i,h)
            controlgross=(
                gross(sequence,j,h) if record["pair_status"]=="MATCHED" else None)
            record[f"spike_h{h}_gross"]=eventgross
            record[f"control_h{h}_gross"]=controlgross
            record[f"paired_h{h}_gross_difference"]=(
                eventgross-controlgross
                if eventgross is not None and controlgross is not None else None)
        matched.append(record)
    return matched


def summary_for_pairs(rows):
    result={}
    for group in GROUPS:
        subset=[x for x in rows if x["group"]==group]
        matched=[x for x in subset if x["pair_status"]=="MATCHED"]
        stats={
            "signal_events":len(subset), "paired":len(matched),
            "no_matched_control":sum(x["pair_status"]=="NO_MATCHING_CONTROL" for x in subset),
            "event_T3_right_censored":sum(x["pair_status"]=="EVENT_T3_RIGHT_CENSORED" for x in subset),
            "matched_by_stock":dict(sorted(
                (code,sum(x["stock_id"]==code for x in matched)) for code in TICKERS)),
            "matching_protocol":"greedy_nearest_same_stock_calendar_year_Tminus1_pattern",
        }
        if stats["signal_events"]!=sum(stats[k] for k in (
            "paired","no_matched_control","event_T3_right_censored")):
            raise ValueError("Unaccounted signal selection / missing controls")
        for h in HORIZONS:
            valid=[x for x in matched if x[f"paired_h{h}_gross_difference"] is not None]
            differences=[x[f"paired_h{h}_gross_difference"] for x in valid]
            starts=[x[f"spike_h{h}_gross"] for x in valid]
            refs=[x[f"control_h{h}_gross"] for x in valid]
            stats[str(h)]={
                "matched_with_both_forward_endpoints":len(valid),
                "event_or_control_right_censored":len(matched)-len(valid),
                "mean_spike_gross_pct":round(statistics.mean(starts)*100,4) if valid else None,
                "mean_control_gross_pct":round(statistics.mean(refs)*100,4) if valid else None,
                "mean_spike_minus_control_percentage_points":round(
                    statistics.mean(differences)*100,4) if valid else None,
                "median_pair_difference_percentage_points":round(
                    statistics.median(differences)*100,4) if valid else None,
                "fraction_pairs_with_positive_difference":round(
                    sum(x>0 for x in differences)/len(differences),6) if valid else None,
                "mean_spike_gross_minus_0_38pct_cost_sensitivity":round(
                    100 * statistics.mean([(1+x)*(1-COST_FRACTION)-1 for x in starts]),4
                ) if valid else None,
                "mean_control_gross_minus_0_38pct_cost_sensitivity":round(
                    100 * statistics.mean([(1+x)*(1-COST_FRACTION)-1 for x in refs]),4
                ) if valid else None,
            }
        result[group]=stats
    return result


def validate_prior_pilot_result(result):
    """First return is the prior pilot manifest, second is the 192-row event list."""
    if not isinstance(result, tuple) or len(result) != 2:
        raise ValueError("Previous pilot replay returned wrong container")
    prior_manifest, previous = result
    if (not isinstance(prior_manifest, dict) or not isinstance(previous, list)
        or prior_manifest.get("event_count") != EXPECTED_SPIKES
        or prior_manifest.get("full_market_backtest_enabled") is not False
        or len(previous) != EXPECTED_SPIKES):
        raise ValueError("Archived prior real pilot evidence drifted")
    return prior_manifest, previous


def compute(root):
    """First re-verify all original source SHA256 and the full prior pilot."""
    prior_manifest, previous = validate_prior_pilot_result(recompute_pilot(root))
    bars=load_price_history(root)
    event_map={}
    index={}
    for code in TICKERS:
        seq=bars[code]
        index[code]={r["date"]:i for i,r in enumerate(seq)}
        if len(index[code])!=len(seq):
            raise ValueError("Missing/duplicated daily price day")
        event_map[code]={index[code][e["date"]] for e in previous if e["stock_id"]==code}
    candidate={code:controls_for_stock(bars[code],event_map[code]) for code in TICKERS}
    rows=[]
    for group in GROUPS:
        rows.extend(pair_group(group,previous,bars,candidate,index))
    stats=summary_for_pairs(rows)
    return {
        "schema_version":1, "state":"THREE_REAL_STOCKS_MATCHED_CONTROL_EXPLORATORY_ONLY",
        "source_artifact_run":PREVIOUS_SOURCE_RUN,
        "prior_descriptive_pilot_run":PREVIOUS_PILOT_RUN,
        "original_archive_immutable_sha256":PINNED,
        "selection":"three_originally_preselected_surviving_stocks_not_market_universe",
        "sample_event_count":EXPECTED_SPIKES,
        "control_eligible_t_red_nonspikes":{code:len(candidate[code]) for code in TICKERS},
        "same_symbol_and_calendar_year":True,
        "nearest_stock_bar_max_distance":WINDOW,
        "exclude_controls_within_any_volume_event_bar_distance":EXPOSURE,
        "match_t_minus_one_pattern_for_each_group":True,
        "control_selected_without_outcome_values":True,
        "future_control_dates_may_be_selected_expost":True,
        "control_near_corporate_action_verified":False,
        "next_observed_bar_is_official_exchange_session_verified":False,
        "unadjusted_prices":True,
        "cost_fraction_for_sensitivity_only":COST_FRACTION,
        "pattern_groups_overlap":True,
        "no_robust_causal_inference_or_multiple_testing_correction":True,
        "stats":stats,
        **{k:False for k in SAFETY},
    }, rows


def output_csv(rows):
    f=io.StringIO(newline="")
    writer=csv.DictWriter(f,fieldnames=OUTPUT_FIELDS,lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k:"" if r[k] is None else r[k] for k in OUTPUT_FIELDS})
    return f.getvalue().encode("utf-8")


def run(root,out):
    out.mkdir(parents=True,exist_ok=False)
    try:
        manifest,rows=compute(root)
        data=output_csv(rows)
        (out/"matched_nonspike_red_k_controls.csv").write_bytes(data)
        manifest["derived_csv_sha256"]=digest(data)
        manifest["derived_csv_bytes"]=len(data)
    except (ValueError,TypeError,OSError,KeyError,IndexError,OverflowError) as e:
        manifest={"schema_version":1,"state":"STOP_ERROR","error":str(e)[:250],
                  **{k:False for k in SAFETY}}
    (out/"manifest.json").write_text(
        json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return manifest


def verify(root,out):
    errors=[]
    try:
        observed=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        derived,rows=compute(root)
        if observed.get("state")!=derived["state"]:
            errors.append("Forbidden source study state")
        for k in SAFETY:
            if observed.get(k) is not False:
                errors.append("Unsupported historical/PIT/causal claim: "+k)
        for k,v in derived.items():
            if observed.get(k)!=v:
                errors.append("Source-pinned independent replay mismatch: "+k)
        p=out/"matched_nonspike_red_k_controls.csv"
        if p.is_symlink() or not p.is_file():
            errors.append("Derived pair ledger missing/symlinked")
        else:
            actual=p.read_bytes()
            if (actual!=output_csv(rows)
                or digest(actual)!=observed.get("derived_csv_sha256")
                or len(actual)!=observed.get("derived_csv_bytes")):
                errors.append("Matched-control ledger derived CSV changed from source")
    except (ValueError,TypeError,OSError,KeyError,IndexError,OverflowError):
        errors.append("Original price source or control matching invalid")
    verdict={
      "status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
      "exit_code":2 if errors else 3, "errors":errors,
      "pending":[
        "Controls are ex-post nearest date within 63 stock-bars, not randomized; unmatched signals must NOT disappear in interpretation",
        "Only 3 originally selected surviving stocks, 2023-2026, no 2006-2025 full-market delisted universe",
        "Near action unknown for non-events; raw prices unadjusted and calendar/halts unverified",
        "Overlapping patterns, market regimes, contemporaneous red candles, confounding and multiple testing remain",
        "Not actual next-open fills, robust causal effect, or verified investment PnL; no trading permitted",
      ],
      "real_market_backtest_enabled":False,
      "historical_issuer_universe_verified":False,
      "source_experiment_can_promote_live_strategy":False,
    }
    (out/"quality_gate.json").write_text(
        json.dumps(verdict,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return verdict


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--prior",required=True,type=Path)
    parser.add_argument("--out",type=Path,default=Path("three-stock-matched-controls"))
    parser.add_argument("--verify",action="store_true")
    args=parser.parse_args()
    if args.verify:
        v=verify(args.prior,args.out)
        print(json.dumps(v,ensure_ascii=False))
        raise SystemExit(v["exit_code"])
    m=run(args.prior,args.out)
    print(json.dumps({"state":m.get("state"),
      "matched_T3":{k:{"pairs":v["3"]["matched_with_both_forward_endpoints"],
         "event_pct":v["3"]["mean_spike_gross_pct"],
         "control_pct":v["3"]["mean_control_gross_pct"],
         "diff_pp":v["3"]["mean_spike_minus_control_percentage_points"],
         "unmatched":v["no_matched_control"],
         "censored":v["event_T3_right_censored"]} for k,v in m.get("stats",{}).items()},
         "error":m.get("error")},ensure_ascii=False))


if __name__=="__main__":
    main()
