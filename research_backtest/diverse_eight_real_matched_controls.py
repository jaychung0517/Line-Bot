"""Eight original real stocks: quality-matched historical NON-VOLUME controls.

An exploratory, retrospectively matched price pattern comparison only.
Uses archived PRIVATE FinMind Free NONCOMMERCIAL per-code source; no market
requests, no legal issuer PIT or adjusted actual trading profit inference.
"""
from __future__ import annotations
import argparse,csv,io,hashlib,json,math,statistics
from collections import Counter
from pathlib import Path
from research_backtest.diverse_eight_qa_pattern_replay import (
    event_evidence,classify_quality,valid_provider_record,
    PATTERNS,HORIZONS,OUTPUT_COLS,GROUPS,encode_csv
)
from research_backtest.real_three_stock_event_study import classify_pre_volume
from research_backtest.diverse_issuer_real_source_inventory import PLAN

SOURCE_RUN=43172586047
MAX_DISTANCE=63
EMBARGO=10
SAFETY=("full_market_pit_backtest_verified","historic_same_issuer_verified",
        "total_return_adjustment_verified","market_session_fills_verified",
        "causal_volume_effect_verified","investable_net_pnl_verified")
FIELDS=("group","stock_id","event_day","event_year","source_event_initial_qa",
        "source_event_strict_outcome_qa","match_status","reference_nonspike_day",
        "observed_stock_bar_distance","control_is_strict_source_qa",
        *("event_tplus"+str(h)+"_gross" for h in HORIZONS),
        *("control_tplus"+str(h)+"_gross" for h in HORIZONS),
        *("pair_difference_tplus"+str(h)+"_pp" for h in HORIZONS))


def sha(raw:bytes)->str:
    return hashlib.sha256(raw).hexdigest()


def price_data(root:Path,source_rows):
    original_manifest=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    source_map={x["stock_id"] for x in source_rows}
    if source_map!={x[0] for x in PLAN}:
        raise ValueError("Original eight real source stock-code set changed")
    stock_data={}
    for entry in original_manifest["quality"]:
        code=entry["code"]
        raw=json.loads((root/entry["original_source_files"]["price"]["path"]).read_text(encoding="utf-8"))
        dividend=json.loads((root/entry["original_source_files"]["dividend"]["path"]).read_text(encoding="utf-8"))
        with (root/entry["derived_source_files"]["bars"]["path"]).open(encoding="utf-8",newline="") as f:
            parsed=list(csv.DictReader(f))
        bars=[{**r,**{k:float(r[k]) for k in
               ("open","high","low","close","volume_shares","turnover_twd")}} for r in parsed]
        idx={r["date"]:i for i,r in enumerate(bars)}
        original_idx={r["date"]:i for i,r in enumerate(raw)}
        bad={i for i,r in enumerate(raw) if not valid_provider_record(r)}
        event_indexes={idx[r["event_day"]] for r in source_rows if r["stock_id"]==code}
        limited_actions={str(x["date"]) for x in dividend if isinstance(x,dict) and "date" in x}
        known_action_indexes={idx[d] for d in limited_actions if d in idx}
        stock_data[code]=dict(bars=bars,raw=raw,index=idx,raw_index=original_idx,
                             bad=bad,event_indexes=event_indexes,
                             action_dates=limited_actions,action_indexes=known_action_indexes,
                             evaluate_from=entry["evaluate_from"])
    return stock_data


def eligible_controls(stock):
    bars=stock["bars"]
    source_spikes=stock["event_indexes"]
    results=[]
    for i in range(500,len(bars)-max(HORIZONS)):
        row=bars[i]
        if (row["date"]<stock["evaluate_from"] or
            row["close"]<=row["open"] or i in source_spikes or
            any(abs(i-s)<=EMBARGO for s in source_spikes)):
            continue
        v=row["volume_shares"]
        previous=bars[:i]
        volumes=[previous[-1]["volume_shares"],
                 sum(x["volume_shares"] for x in previous[-5:])/5,
                 sum(x["volume_shares"] for x in previous[-60:])/60]
        if any(d>0 and v/d>=2 for d in volumes):
            # Potential unrecorded T-close event; fail closed rather than control.
            raise ValueError("Unrecognized red-volume event in historical control pool")
        raw_i=stock["raw_index"].get(row["date"])
        if raw_i is None:
            raise ValueError("Source control day not found in original provider record")
        near=any(abs(i-j)<=3 for j in stock["action_indexes"])
        end=bars[i+max(HORIZONS)]["date"]
        forward_action=any(row["date"]<d<=end for d in stock["action_dates"])
        quality=classify_quality(raw_i,stock["bad"],near,forward_action,True)
        if not quality["strict_forward_action_qa_pass"]:
            continue
        results.append((i,classify_pre_volume(previous)))
    return results


def assign_pairs(group,source_events,stock_data,candidates):
    """Greedy nearest by code/day; controls are not reused WITHIN group."""
    used=set()
    output=[]
    for e in sorted(source_events,key=lambda x:(x["stock_id"],x["event_day"])):
        if group!="ALL_EVENTS" and not e[group]:
            continue
        code=e["stock_id"]
        s=stock_data[code]
        bars=s["bars"]
        event_i=s["index"][e["event_day"]]
        state=("SOURCE_QUALITY_EXCLUDED" if not e["initial_source_qa_pass"] else
               "FORWARD_ACTION_OR_CENSOR" if not e["strict_forward_action_qa_pass"] else
               "NOT_MATCHED")
        chosen=None
        if state=="NOT_MATCHED":
            available=[j for j,feature in candidates[code]
               if abs(j-event_i)<=MAX_DISTANCE and
               bars[j]["date"][:4]==e["event_year"] and
               (code,j) not in used and
               (group=="ALL_EVENTS" or feature[group])]
            if available:
                chosen=min(available,key=lambda j:(abs(j-event_i),j))
                used.add((code,chosen))
                state="MATCHED"
        entry=dict(group=group,stock_id=code,event_day=e["event_day"],
                   event_year=e["event_year"],
                   source_event_initial_qa=e["initial_source_qa_pass"],
                   source_event_strict_outcome_qa=e["strict_forward_action_qa_pass"],
                   match_status=state,
                   reference_nonspike_day=bars[chosen]["date"] if chosen is not None else "",
                   observed_stock_bar_distance=abs(chosen-event_i) if chosen is not None else None,
                   control_is_strict_source_qa=chosen is not None)
        for h in HORIZONS:
            event_g=e["gross_unfilled_tplus1open_to_tplus"+str(h)+"close"]
            control_g=(bars[chosen+h]["close"]/bars[chosen+1]["open"]-1
                       if chosen is not None else None)
            if control_g is not None and not math.isfinite(control_g):
                raise ValueError("Nonfinite matched control forward observation")
            entry["event_tplus"+str(h)+"_gross"]=event_g
            entry["control_tplus"+str(h)+"_gross"]=control_g
            entry["pair_difference_tplus"+str(h)+"_pp"]=(
                100*(event_g-control_g) if event_g is not None and control_g is not None else None
            )
        output.append(entry)
    return output


def aggregate(rows):
    report={}
    for group in GROUPS:
        subset=[r for r in rows if r["group"]==group]
        status=Counter(r["match_status"] for r in subset)
        cell=dict(
           source_signal_count=len(subset),
           source_initial_qa_pass=sum(r["source_event_initial_qa"] for r in subset),
           source_strict_qa_pass=sum(r["source_event_strict_outcome_qa"] for r in subset),
           paired=status["MATCHED"],
           no_suitable_control=status["NOT_MATCHED"],
           source_qa_rejected=status["SOURCE_QUALITY_EXCLUDED"],
           forward_action_or_censored=status["FORWARD_ACTION_OR_CENSOR"],
           matched_ticker_counts=dict(sorted(Counter(
               r["stock_id"] for r in subset if r["match_status"]=="MATCHED").items())),
           matched_era_counts={
              "HISTORIC_2006_2016":sum(r["match_status"]=="MATCHED" and r["event_year"]<="2016" for r in subset),
              "MODERN_2020_2025":sum(r["match_status"]=="MATCHED" and "2020"<=r["event_year"]<="2025" for r in subset),
           },
        )
        if cell["source_signal_count"]!=sum(cell[k] for k in (
          "paired","no_suitable_control","source_qa_rejected","forward_action_or_censored")):
            raise ValueError("Control matching silently dropped a signal outcome")
        for h in HORIZONS:
            b=[r for r in subset if r["match_status"]=="MATCHED" and
               r["pair_difference_tplus"+str(h)+"_pp"] is not None]
            diffs=[r["pair_difference_tplus"+str(h)+"_pp"] for r in b]
            e=[100*r["event_tplus"+str(h)+"_gross"] for r in b]
            c=[100*r["control_tplus"+str(h)+"_gross"] for r in b]
            units=set(r["stock_id"]+"-"+r["event_year"] for r in b)
            cell[str(h)]=dict(
                valid_pair_count=len(diffs),right_censored_within_pairs=cell["paired"]-len(diffs),
                mean_spike_gross_pct=round(statistics.mean(e),5) if b else None,
                mean_control_gross_pct=round(statistics.mean(c),5) if b else None,
                mean_spike_minus_control_pp=round(statistics.mean(diffs),5) if b else None,
                median_spike_minus_control_pp=round(statistics.median(diffs),5) if b else None,
                fraction_spike_beats_control=round(sum(v>0 for v in diffs)/len(diffs),6) if b else None,
                unique_ticker_year_units=len(units),
            )
        report[group]=cell
    return report


def csv_bytes(rows):
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=FIELDS,lineterminator="\n")
    w.writeheader()
    for row in rows:
        w.writerow({k:("" if row[k] is None else row[k]) for k in FIELDS})
    return f.getvalue().encode("utf-8")


def compute(root:Path):
    events,_=event_evidence(root)  # independently replay original SHA256 and all 875
    stocks=price_data(root,events)
    candidates={k:eligible_controls(stocks[k]) for k in stocks}
    rows=[]
    for group in GROUPS:
        rows.extend(assign_pairs(group,events,stocks,candidates))
    stats=aggregate(rows)
    metadata=dict(
       schema_version=1,state="EIGHT_REAL_STOCK_NON_SPIKE_CONTROLS_EXPLORATORY_ONLY",
       source_run=SOURCE_RUN,source_tickers=[x[0] for x in PLAN],
       source_875_event_replay_passed=True,source_signal_count=875,
       control_candidate_counts={k:len(v) for k,v in candidates.items()},
       match_same_ticker_calendar_year=True,match_t_minus_one_same_named_pattern=True,
       max_observed_stock_bars_distance=MAX_DISTANCE,
       forbid_control_within_source_spike_stock_bars=EMBARGO,
       require_control_strict_raw_qa_and_limited_forward_actions=True,
       controls_are_selected_expost_not_executable=True,
       per_group_greedy_without_control_replacement=True,
       event_group_membership_can_overlap=True,
       allowed_return="UNFILLED_Tplus1_open_to_TplusH_close_raw_unadjusted",
       no_causal_or_statistical_significance_inference=True,
       provider_source_free_noncommercial_private=True,
       stats=stats,**{k:False for k in SAFETY},
    )
    return metadata,rows


def run(source:Path,out:Path):
    out.mkdir(parents=True,exist_ok=False)
    try:
        manifest,rows=compute(source)
        data=csv_bytes(rows)
        (out/"eight_event_vs_no_spike_pair_ledger.csv").write_bytes(data)
        manifest["derived_csv_sha256"]=sha(data)
        manifest["derived_csv_bytes"]=len(data)
    except (ValueError,OSError,TypeError,KeyError,IndexError,OverflowError) as e:
        manifest=dict(schema_version=1,state="STOP_ERROR",reason=str(e)[:240],
                      **{k:False for k in SAFETY})
    (out/"manifest.json").write_text(
       json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    return manifest


def verify(source:Path,out:Path):
    errors=[]
    try:
        observed=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        actual,rows=compute(source)
        if observed.get("state")!=actual["state"]:
            errors.append("Derived paired study unauthorized state")
        for k in SAFETY:
            if observed.get(k) is not False:
                errors.append("Unsupported issuer/PIT/causal return assertion "+k)
        for k,v in actual.items():
            if observed.get(k)!=v:errors.append("Original source replay mismatch "+k)
        p=out/"eight_event_vs_no_spike_pair_ledger.csv"
        if p.is_symlink() or not p.is_file():
            errors.append("Missing/unsafe pair ledger")
        elif (p.read_bytes()!=csv_bytes(rows)
              or sha(p.read_bytes())!=observed.get("derived_csv_sha256")
              or len(p.read_bytes())!=observed.get("derived_csv_bytes")):
            errors.append("New pair ledger changed from original source")
    except (ValueError,OSError,TypeError,KeyError,IndexError,OverflowError):
        errors.append("Independent original archive or matched pairs cannot replay")
    verdict=dict(status="STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        exit_code=2 if errors else 3,errors=errors,
        pending=[
           "Nonrandom 8-company mixed eras not an unbiased TWSE/TPEx common-equity market universe",
           "Ex-post strict future quality checks exclude invalid outcomes and must NEVER be traded as T signals",
           "Controls may be AFTER matched volume event and cannot be selected prospectively",
           "Only provider dividend date flags, not verified ex-dividend adjusted returns/rights/capital actions",
           "Retrospective code-level terminated listings do not prove historical same legal issuer or fill day",
           "No stock/sector/market matched benchmark, no robust cluster inference, no untouched forward OOS",
           "User scanner, brokerage, LINE, Kronos unaffected; NOT an investable/causal efficacy result",
        ],
        full_market_backtest_enabled=False,investable_strategy_pnl_verified=False)
    (out/"quality_gate.json").write_text(
       json.dumps(verdict,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    return verdict


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--out",default=Path("diverse-eight-matched-controls"),type=Path)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    if args.verify:
        verdict=verify(args.source,args.out)
        print(json.dumps(verdict,ensure_ascii=False))
        raise SystemExit(verdict["exit_code"])
    m=run(args.source,args.out)
    print(json.dumps({"state":m.get("state"),
         "control_candidate_counts":m.get("control_candidate_counts"),
         "T3":{k:{"source":x["source_signal_count"],"strict_qa":x["source_strict_qa_pass"],
                 "paired":x["paired"],"unmatched":x["no_suitable_control"],
                 "mean_difference_pp":x["3"]["mean_spike_minus_control_pp"]}
                for k,x in m.get("stats",{}).items()},
         "reason":m.get("reason")},ensure_ascii=False))


if __name__=="__main__":
    main()
