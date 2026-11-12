"""Offline cluster-dependence sensitivity of real matched volume-event controls.

Three PRESELECTED surviving stocks only; no causal effect, no return trading.
Cluster rules use only event dates, NEVER outcome, matched status or hindsight
company data. Replays original private noncommercial FinMind archive and the
prior matched-control source exactly. No HTTP, raw OHLCV redistribution.
"""
from __future__ import annotations
import argparse,csv,hashlib,io,json,statistics
from collections import Counter
from pathlib import Path
from research_backtest.real_three_stock_matched_controls import (
    compute as original_match, output_csv as original_csv,
    load_price_history, GROUPS, HORIZONS, TICKERS,
)

ORIGINAL_SOURCE_RUN=43159467288
MATCHED_SOURCE_RUN=43164579176
OLD_MANIFEST_SHA="813105dad0d9e6e255a787c56754ab876a7a65a4e0f71b941546ec85e6c93f10"
OLD_MATCHED_CSV_SHA="81ff57d73ba45a2e649622f6cf9aea4deaf4c87ae003994572d24aa86438bbd2"
GAPS=(0,5,10,20)
# 0 is original/no cluster spacing; 5/10/20 are EXPLORATORY
FLAGS=("full_market_backtest_enabled","independent_events_verified",
       "corporate_actions_adjusted","issuer_day_pit_verified",
       "causal_volume_uplift_verified","trade_fills_verified",
       "investable_portfolio_pnl_verified")
FIELDS=("group","stock_id","signal_day","prior_pair_status","control_day",
        "gross_pair_diff_t3","cluster_keep_gap0","cluster_keep_gap5",
        "cluster_keep_gap10","cluster_keep_gap20",
        "last_kept_spike_distance_at_gap10","action_qa")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def load_replayed(original:Path, matched:Path, *, expected_csv=OLD_MATCHED_CSV_SHA,
                  expected_manifest=OLD_MANIFEST_SHA):
    if any(p.is_symlink() or not p.is_dir() for p in (original,matched)):
        raise ValueError("Original or derived input source is unsafe/missing")
    computed,rows=original_match(original)
    if computed.get("state")!="THREE_REAL_STOCKS_MATCHED_CONTROL_EXPLORATORY_ONLY":
        raise ValueError("Unexpected old original real study state")
    mfile=matched/"manifest.json"
    csvfile=matched/"matched_nonspike_red_k_controls.csv"
    qfile=matched/"quality_gate.json"
    if any(p.is_symlink() or not p.is_file() for p in (mfile,csvfile,qfile)):
        raise ValueError("Archived previous manifest/CSV/gate missing or symlinked")
    metadata=mfile.read_bytes()
    blob=csvfile.read_bytes()
    if sha(metadata)!=expected_manifest or sha(blob)!=expected_csv:
        raise ValueError("Previous source SHA256 pin mismatch")
    old=json.loads(metadata.decode("utf-8"))
    gate=json.loads(qfile.read_text(encoding="utf-8"))
    if (old.get("state")!=computed["state"] or
        old.get("sample_event_count")!=192 or
        old.get("source_artifact_run")!=ORIGINAL_SOURCE_RUN or
        old.get("full_market_backtest_enabled") is not False or
        old.get("derived_csv_sha256")!=sha(blob) or
        old.get("derived_csv_bytes")!=len(blob) or
        gate.get("status")!="STOP_REVIEW_REQUIRED" or gate.get("errors")!=[]):
        raise ValueError("Previous quality gate incorrectly promoted/computed")
    for k,v in computed.items():
        if old.get(k)!=v:
            raise ValueError("Prior real study source replay differs: "+k)
    if blob!=original_csv(rows):
        raise ValueError("Prior 192-event matched CSV does not independently replay")
    if len(rows)!=320 or len([r for r in rows if r["group"]=="ALL_EVENTS"])!=192:
        raise ValueError("The original matched source event denominator changed")
    return rows,old


def retain_signals_by_stock_day(rows,bar_index,gap):
    """Greedy earliest event on each ticker; no label/return/match choices."""
    all_events=sorted((r["stock_id"],r["spike_day"])
                      for r in rows if r["group"]=="ALL_EVENTS")
    if len(all_events)!=192 or len(set(all_events))!=192:
        raise ValueError("Duplicated/missing 192 original spike event dates")
    selected=set()
    prev={}
    distance={}
    for code,day in all_events:
        if code not in bar_index or day not in bar_index[code]:
            raise ValueError("Signal date absent in pinned real ticker bars")
        index=bar_index[code][day]
        d=index-prev[code] if code in prev else None
        distance[(code,day)]=d
        if d is None or d>gap:
            selected.add((code,day))
            prev[code]=index
    return selected,distance


def sensitivity(rows,bars):
    if sorted(bars)!=sorted(TICKERS):
        raise ValueError("Not the original three ticker price sources")
    index={code:{r["date"]:i for i,r in enumerate(bars[code])}
           for code in TICKERS}
    kept={gap:retain_signals_by_stock_day(rows,index,gap) for gap in GAPS}
    sample_counts={str(g):len(kept[g][0]) for g in GAPS}
    if sample_counts["0"]!=192:
        raise ValueError("Gap 0 must keep 192 original events")
    ledger=[]
    for r in rows:
        code,day=r["stock_id"],r["spike_day"]
        pair=r["paired_h3_gross_difference"]
        ledger.append({
           "group":r["group"],"stock_id":code,"signal_day":day,
           "prior_pair_status":r["pair_status"],
           "control_day":r["nonspike_control_day"],
           "gross_pair_diff_t3":pair,
           **{"cluster_keep_gap"+str(g):(code,day) in kept[g][0] for g in GAPS},
           "last_kept_spike_distance_at_gap10":kept[10][1][(code,day)],
           "action_qa":r["event_action_qa"],
        })
    report={}
    for g in GAPS:
        selected=kept[g][0]
        group_data={}
        for group in GROUPS:
            entire=[r for r in rows if r["group"]==group]
            filtered=[r for r in entire if (r["stock_id"],r["spike_day"]) in selected]
            pairstatus=Counter(r["pair_status"] for r in filtered)
            entry={
                "original_signal_count":len(entire),
                "retained_signal_count":len(filtered),
                "excluded_as_cluster_repeat":len(entire)-len(filtered),
                "matched":pairstatus["MATCHED"],
                "unmatched":pairstatus["NO_MATCHING_CONTROL"],
                "t3_right_censored":pairstatus["EVENT_T3_RIGHT_CENSORED"],
                "by_ticker":dict(sorted(Counter(r["stock_id"] for r in filtered).items())),
            }
            if sum(entry[x] for x in ("matched","unmatched","t3_right_censored"))!=len(filtered):
                raise ValueError("Retained selection dropped unknown matched status")
            for h in HORIZONS:
                key="paired_h"+str(h)+"_gross_difference"
                use=[r for r in filtered if r["pair_status"]=="MATCHED" and r[key] is not None]
                diffs=[100*r[key] for r in use]
                starts=[100*r["spike_h"+str(h)+"_gross"] for r in use]
                controls=[100*r["control_h"+str(h)+"_gross"] for r in use]
                clusters=sorted(set(r["stock_id"]+"-"+r["spike_day"][:4] for r in use))
                leave_one=[]
                for unit in clusters:
                    rest=[100*r[key] for r in use
                          if r["stock_id"]+"-"+r["spike_day"][:4]!=unit]
                    if rest:
                        leave_one.append({"excluded_ticker_year":unit,
                                          "remaining_n":len(rest),
                                          "mean_diff_pp":round(statistics.mean(rest),5)})
                entry[str(h)]={
                    "observed_matched_pairs":len(diffs),
                    "matched_missing_horizon":entry["matched"]-len(diffs),
                    "mean_event_gross_pct":round(statistics.mean(starts),5) if diffs else None,
                    "mean_control_gross_pct":round(statistics.mean(controls),5) if diffs else None,
                    "mean_pair_diff_pp":round(statistics.mean(diffs),5) if diffs else None,
                    "median_pair_diff_pp":round(statistics.median(diffs),5) if diffs else None,
                    "positive_difference_fraction":round(sum(x>0 for x in diffs)/len(diffs),6) if diffs else None,
                    "distinct_ticker_year_units":len(clusters),
                    "leave_one_ticker_year_out":leave_one,
                    "loo_min_diff_pp":min((x["mean_diff_pp"] for x in leave_one),default=None),
                    "loo_max_diff_pp":max((x["mean_diff_pp"] for x in leave_one),default=None),
                }
            group_data[group]=entry
        report[str(g)]=group_data
    return report,ledger,sample_counts


def csv_bytes(rows):
    output=io.StringIO(newline="")
    writer=csv.DictWriter(output,fieldnames=FIELDS,lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({name:("" if row[name] is None else row[name]) for name in FIELDS})
    return output.getvalue().encode("utf-8")


def compute(original,matched,**kwargs):
    rows,old=load_replayed(original,matched,**kwargs)
    bars=load_price_history(original)
    results,ledger,counts=sensitivity(rows,bars)
    metadata={
      "schema_version":1,"state":"REAL_3_STOCKS_CLUSTER_EMBARGO_SENSITIVITY_ONLY",
      "source_runs":{"original":ORIGINAL_SOURCE_RUN,"matched":MATCHED_SOURCE_RUN},
      "source_sha256":{"matched_manifest":OLD_MANIFEST_SHA,
                       "matched_derived":OLD_MATCHED_CSV_SHA},
      "original_events":192,"original_derived_group_rows":len(rows),
      "cluster_embargo_stock_bars":list(GAPS),
      "cluster_policy":"per_ticker_keep_earliest_spike_independent_of_matched_status_price_patterns_or_outcomes",
      "sensitivity_exploratory_not_preregistered":True,
      "matching_params_inherited_without_rematching_controls":True,
      "stock_year_loo_not_confidence_intervals":True,
      "no_company_action_adjustments_or_causal_trading_claims":True,
      "counts":counts,
      "groups":results,
      **{k:False for k in FLAGS},
    }
    return metadata,ledger


def run(original,matched,out,**kwargs):
    out.mkdir(parents=True,exist_ok=False)
    try:
        manifest,rows=compute(original,matched,**kwargs)
        blob=csv_bytes(rows)
        (out/"cluster_signal_inclusion_ledger.csv").write_bytes(blob)
        manifest["derived_sha256"]=sha(blob)
        manifest["derived_bytes"]=len(blob)
    except (ValueError,TypeError,OSError,KeyError,IndexError,OverflowError) as exc:
        manifest={"schema_version":1,"state":"STOP_ERROR",
                  "reason":str(exc)[:230],**{k:False for k in FLAGS}}
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    return manifest


def verify(original,matched,out,**kwargs):
    errors=[]
    try:
        persisted=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        expected,rows=compute(original,matched,**kwargs)
        if persisted.get("state")!=expected["state"]:
            errors.append("Original source cohort was not safely processed")
        for key in FLAGS:
            if persisted.get(key) is not False:
                errors.append("Unverified full market/causal/independence trade claim: "+key)
        for key,val in expected.items():
            if persisted.get(key)!=val:
                errors.append("Original sources fail independent re-derivation: "+key)
        p=out/"cluster_signal_inclusion_ledger.csv"
        if p.is_symlink() or not p.is_file():
            errors.append("Missing or unsafe derived cohort inclusion ledger")
        else:
            actual=p.read_bytes()
            if actual!=csv_bytes(rows) or sha(actual)!=persisted.get("derived_sha256") or len(actual)!=persisted.get("derived_bytes"):
                errors.append("Derived cluster ledger changed after source replay")
    except (ValueError,TypeError,OSError,KeyError,IndexError,OverflowError):
        errors.append("Source archive or matched cohort cannot independently replay")
    gate={
      "status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
      "exit_code":2 if errors else 3,"errors":errors,
      "pending":[
         "Embargo 5/10/20 stock-bars chosen after seeing original results: exploratory sensitivity only",
         "Keep earliest signal regardless pattern and match; many filtered pattern cells have < 5 matched independent signals",
         "LOO unit is ticker-year; not a sampling CI or proof of independent market waves",
         "Only three preselected surviving stocks, 2023-26 raw price samples and prior ex-post matched controls",
         "Corporate actions, session/halts, PIT issuer-day membership, trade fills, market baseline not verified",
         "No strategy can be promoted until larger diverse pre-registered out-of-sample study"
      ],
      "full_market_backtest_enabled":False,"investable_pnl_verified":False,
      "next_stage_started":False,
    }
    (out/"quality_gate.json").write_text(json.dumps(gate,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    return gate


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original",required=True,type=Path)
    p.add_argument("--matched",required=True,type=Path)
    p.add_argument("--out",default=Path("real-cluster-sensitivity"),type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        result=verify(a.original,a.matched,a.out)
        print(json.dumps(result,ensure_ascii=False))
        raise SystemExit(result["exit_code"])
    m=run(a.original,a.matched,a.out)
    print(json.dumps({"state":m.get("state"),"counts":m.get("counts"),
       "summary_t3":{gap:{k:{"signal_n":v["retained_signal_count"],
                 "matched_n":v["3"]["observed_matched_pairs"],
                 "mean_diff_pp":v["3"]["mean_pair_diff_pp"]}
                 for k,v in groups.items() if k in (
                    "ALL_EVENTS","prior_20d_breakout","prior_52w_breakout","bullish_fvg")}
           for gap,groups in m.get("groups",{}).items()},
        "reason":m.get("reason")},ensure_ascii=False))


if __name__=="__main__":
    main()
