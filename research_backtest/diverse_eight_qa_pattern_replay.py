"""Eight-stock real historical T-1 pattern audit; source quality FIRST.

Reads only pre-archived PRIVATE, noncommercial provider source data.
No live market HTTP, no ordinary-share PIT certification, no executable PnL.
Outcome QA may look FORWARD to exclude contaminated observed returns, never
to decide ex-ante signal eligibility. Original pattern features use T-1.
"""
from __future__ import annotations

import argparse,csv,io,hashlib,json,math,statistics
from pathlib import Path
from research_backtest.diverse_issuer_real_source_inventory import PLAN,RESEARCH_LOCKS
from research_backtest.diverse_issuer_source_gate import replay as source_gate
from research_backtest.real_three_stock_event_study import (
    classify_pre_volume,PATTERNS,HORIZONS,COST_FRACTION
)

SOURCE_RUN=43172586047
SOURCE_ZIP_SHA256="24881c6e8d5576787ed309a6196ce9527fdbfe50a764e96222ba95f1b3667a8a"
RAW_PRE=252
RAW_AFTER=10
EXPOST_LIMITS=("full_market_2006_2025_verified","ordinary_equity_issuer_pit_verified",
              "all_corporate_actions_adjusted","realistic_fill_verified",
              "tradable_net_pnl_verified","causal_signal_effect_verified")
OUTPUT_COLS=("stock_id","event_day","event_year","cohort",
             "pre_features_asof","raw_pre252_invalid","raw_post10_invalid",
             "near_provider_dividend_date","provider_dividend_date_in_forward_10_bars",
             "has_forward_10_valid_bars","initial_source_qa_pass",
             "strict_forward_action_qa_pass",*PATTERNS,
             *("gross_unfilled_tplus1open_to_tplus"+str(h)+"close" for h in HORIZONS))
GROUPS=("ALL_EVENTS",)+PATTERNS


def sha(data:bytes)->str:
    return hashlib.sha256(data).hexdigest()


def valid_provider_record(r):
    try:
        vals=[float(r[k]) for k in ("open","max","min","close","Trading_Volume","Trading_money")]
        o,hi,lo,c,v,m=vals
        return (all(math.isfinite(z) for z in vals) and
                min(o,hi,lo,c)>0 and v>=0 and m>=0 and
                hi>=max(o,lo,c) and lo<=min(o,hi,c))
    except (KeyError,TypeError,ValueError,OverflowError):
        return False


def classify_quality(raw_index:int,bad_indices:set[int],near_action:bool,
                     action_in_forward:bool|None,forward_complete:bool):
    pre=any(raw_index-RAW_PRE<=j<=raw_index for j in bad_indices)
    post=any(raw_index<j<=raw_index+RAW_AFTER for j in bad_indices)
    initial=not (pre or post or near_action)
    strict=initial and forward_complete and action_in_forward is False
    return dict(raw_pre252_invalid=pre,raw_post10_invalid=post,
                near_provider_dividend_date=near_action,
                provider_dividend_date_in_forward_10_bars=action_in_forward,
                has_forward_10_valid_bars=forward_complete,
                initial_source_qa_pass=initial,
                strict_forward_action_qa_pass=strict)


def read_csv(data:bytes):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"),newline="")))


def event_evidence(root:Path):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Archived source folder missing/symlinked")
    verdict=source_gate(root)
    if verdict["status"]!="STOP_REVIEW_REQUIRED" or verdict["errors"]!=[]:
        raise ValueError("Independent original eight-stock source gate invalid")
    manifest=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("state")!="DIVERSIFIED_EIGHT_CODE_HISTORICAL_SOURCE_INVENTORY_ONLY"
        or manifest.get("summary",{}).get("events_observed")!=875
        or manifest.get("summary",{}).get("usable_bars_observed")!=15136
        or [x["code"] for x in manifest.get("quality",[])]!=[p[0] for p in PLAN]
        or any(manifest.get(k) is not False for k in RESEARCH_LOCKS)):
        raise ValueError("Wrong archived input cohort/count or PIT permissions")
    ledger=[]
    year_summary={}
    for item in manifest["quality"]:
        code=item["code"]
        price_name=item["original_source_files"]["price"]["path"]
        dividend_name=item["original_source_files"]["dividend"]["path"]
        raw=json.loads((root/price_name).read_text(encoding="utf-8"))
        known=json.loads((root/dividend_name).read_text(encoding="utf-8"))
        bar_rows=read_csv((root/item["derived_source_files"]["bars"]["path"]).read_bytes())
        event_rows=read_csv((root/item["derived_source_files"]["events"]["path"]).read_bytes())
        bars=[{**r,**{k:float(r[k]) for k in
               ("open","high","low","close","volume_shares","turnover_twd")}}
              for r in bar_rows]
        if len(event_rows)!=item["event_count"] or len(bars)!=item["valid_price_bars"]:
            raise ValueError("Saved price/event rows do not match original source")
        raw_dates=[str(r.get("date","")) for r in raw]
        if len(raw_dates)!=len(set(raw_dates)):
            raise ValueError("Original archive contains ambiguous duplicate source dates")
        raw_dates_index={d:i for i,d in enumerate(raw_dates)}
        bar_index={r["date"]:i for i,r in enumerate(bars)}
        bad={i for i,r in enumerate(raw) if not valid_provider_record(r)}
        if len(bad)!=sum(item["price_errors"].values()):
            raise ValueError("Invalid original price indices disagree with source gate")
        action_dates={str(r["date"]) for r in known if isinstance(r,dict) and "date" in r}
        for event in event_rows:
            day=event["date"]
            if day not in raw_dates_index or day not in bar_index:
                raise ValueError("Confirmed event not present in source price series")
            raw_i=raw_dates_index[day]
            i=bar_index[day]
            if i<500:
                raise ValueError("T-1 pattern warmup too short")
            values=classify_pre_volume(bars[:i])  # ONLY T-1 known history
            forward_complete=i+RAW_AFTER<len(bars)
            limit_date=bars[i+RAW_AFTER]["date"] if forward_complete else None
            future_action=(any(day<d<=limit_date for d in action_dates)
                           if forward_complete else None)
            quality=classify_quality(
                raw_i,bad,event["action_risk"]=="near_action",
                future_action,forward_complete
            )
            row=dict(stock_id=code,event_day=day,event_year=day[:4],
                     cohort=item["sector_cohort"],
                     pre_features_asof=bars[i-1]["date"],
                     **quality,**values)
            for h in HORIZONS:
                key="gross_unfilled_tplus1open_to_tplus"+str(h)+"close"
                row[key]=(
                    bars[i+h]["close"]/bars[i+1]["open"]-1
                    if i+h<len(bars) else None
                )
                if row[key] is not None and not math.isfinite(row[key]):
                    raise ValueError("Nonfinite event forward gross")
            ledger.append(row)
    ledger.sort(key=lambda r:(r["event_day"],r["stock_id"]))
    if len(ledger)!=875 or len({(r["stock_id"],r["event_day"]) for r in ledger})!=875:
        raise ValueError("Expected 875 distinct pinned historical source events")
    return ledger,manifest


def build_summary(rows):
    summary={}
    for name in GROUPS:
        candidates=[r for r in rows if name=="ALL_EVENTS" or r[name]]
        initial=[r for r in candidates if r["initial_source_qa_pass"]]
        strict=[r for r in candidates if r["strict_forward_action_qa_pass"]]
        subset_by_era={
            "HISTORIC_EXIT_2006_2016":[r for r in strict if r["event_year"]<="2016"],
            "MODERN_2020_2025":[r for r in strict if "2020"<=r["event_year"]<="2025"],
        }
        cell=dict(total_source_events=len(candidates),
                  initial_qa_events=len(initial),
                  strict_qa_events=len(strict),
                  rejected_due_to_pre252_invalid=sum(x["raw_pre252_invalid"] for x in candidates),
                  rejected_due_to_post10_invalid=sum(x["raw_post10_invalid"] for x in candidates),
                  near_limited_dividend_date=sum(x["near_provider_dividend_date"] for x in candidates),
                  forward10_dividend_date=sum(x["provider_dividend_date_in_forward_10_bars"] is True for x in candidates),
                  forward10_right_censored=sum(not x["has_forward_10_valid_bars"] for x in candidates),
                  by_ticker={k:sum(r["stock_id"]==k for r in strict) for k,*_ in PLAN},
                  by_era={era:len(v) for era,v in subset_by_era.items()},
                  )
        for h in HORIZONS:
            key="gross_unfilled_tplus1open_to_tplus"+str(h)+"close"
            good=[r[key] for r in strict if r[key] is not None]
            cell[str(h)]={
                "observed_strict_qa":len(good),
                "mean_gross_pct":round(100*statistics.mean(good),5) if good else None,
                "median_gross_pct":round(100*statistics.median(good),5) if good else None,
                "fraction_positive":round(sum(v>0 for v in good)/len(good),6) if good else None,
                "hypothetical_fee_sensitivity_pct":round(
                    100*statistics.mean((1+v)*(1-COST_FRACTION)-1 for v in good),5
                ) if good else None,
            }
        summary[name]=cell
    return summary


def encode_csv(rows):
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=OUTPUT_COLS,lineterminator="\n")
    w.writeheader()
    for row in rows:
        w.writerow({k:("" if row[k] is None else row[k]) for k in OUTPUT_COLS})
    return f.getvalue().encode("utf-8")


def compute(root:Path):
    rows,_=event_evidence(root)
    result=dict(schema_version=1,
                state="EIGHT_REAL_STOCKS_PRE_EVENT_QUALITY_AND_PATTERN_DESCRIPTIVE_ONLY",
                source_run=SOURCE_RUN,source_github_artifact_sha256=SOURCE_ZIP_SHA256,
                archival_source_verified_and_replayed=True,
                source_events=len(rows),
                source_tickers=[x[0] for x in PLAN],
                source_windows_frozen_before_returns=True,
                initial_filter_p252_and_post10_limited_dividends=True,
                forward10_action_and_coverage_strict_filter=True,
                post_event_quality_checks_not_available_at_T=True,
                source_does_not_certify_exchange_session_or_company_membership=True,
                returns_unfilled_unadjusted_not_pnl=True,
                return_basis="Tplus1_open_to_TplusH_close_on_observed_stock_rows",
                exploratory_filter_was_selected_after_inspecting_source_errors=True,
                corporate_actions_other_than_provider_dividend_dates_unverified=True,
                grouping_eras_not_independent_market_regimes=True,
                stats=build_summary(rows),**{k:False for k in EXPOST_LIMITS})
    return result,rows


def run(root:Path,out:Path):
    out.mkdir(parents=True,exist_ok=False)
    try:
        manifest,rows=compute(root)
        blob=encode_csv(rows)
        (out/"eight_event_source_qa_labels.csv").write_bytes(blob)
        manifest["derived_csv_sha256"]=sha(blob)
        manifest["derived_csv_bytes"]=len(blob)
    except (ValueError,OSError,TypeError,KeyError,IndexError,OverflowError) as exc:
        manifest=dict(schema_version=1,state="STOP_ERROR",reason=str(exc)[:230],
                      **{k:False for k in EXPOST_LIMITS})
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return manifest


def verify(root:Path,out:Path):
    errors=[]
    try:
        persisted=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        expected,rows=compute(root)
        if persisted.get("state")!=expected["state"]:
            errors.append("Unexpected historical quality research state")
        for k in EXPOST_LIMITS:
            if persisted.get(k) is not False:
                errors.append("Unverified issuer/pit/PNL assertion "+k)
        for k,val in expected.items():
            if persisted.get(k)!=val:
                errors.append("Original price archive replay disagrees "+k)
        p=out/"eight_event_source_qa_labels.csv"
        if p.is_symlink() or not p.is_file():
            errors.append("Derived quality/event ledger missing")
        elif (p.read_bytes()!=encode_csv(rows) or
              sha(p.read_bytes())!=persisted.get("derived_csv_sha256") or
              len(p.read_bytes())!=persisted.get("derived_csv_bytes")):
            errors.append("Derived event CSV not independently reproducible")
    except (ValueError,OSError,TypeError,KeyError,IndexError,OverflowError):
        errors.append("Original historical source invalid or missing")
    gate={
        "status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code":2 if errors else 3,"errors":errors,
        "pending":[
            "8 nonrandom code cohorts not a full TWSE/TPEx issuer-day historical security census",
            "Stock code and retrospective exit date do not prove legal issuer identity or actual last tradable day",
            "2479 has contaminated source lookback and must not be imputed as zero-return/no security",
            "The forward 10-row invalid/action quality checks are EX-POST, never a trading signal at T",
            "Only provider dividend dates checked: stock splits, capital reductions, futures, rights, session halts unresolved",
            "Prices are unadjusted, return scenarios unfilled; no validated investable PnL or causal effect",
            "Date ranges and eras differ; no reliable statistical ranking or market benchmark yet",
        ],
        "all_market_backtest_enabled":False,
        "strategy_deployment_enabled":False,
    }
    (out/"quality_gate.json").write_text(json.dumps(gate,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    return gate


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--out",type=Path,default=Path("diverse-eight-pattern-qa"))
    parser.add_argument("--verify",action="store_true")
    a=parser.parse_args()
    if a.verify:
        gate=verify(a.source,a.out)
        print(json.dumps(gate,ensure_ascii=False))
        raise SystemExit(gate["exit_code"])
    m=run(a.source,a.out)
    print(json.dumps({"state":m.get("state"),"source_events":m.get("source_events"),
        "pattern_T3":{p:{"original":v["total_source_events"],
                         "initial_qa":v["initial_qa_events"],
                         "strict_qa":v["strict_qa_events"],
                         "gross_mean_pct":v["3"]["mean_gross_pct"]}
                     for p,v in m.get("stats",{}).items()},
        "error":m.get("reason")},ensure_ascii=False))


if __name__=="__main__":
    main()
