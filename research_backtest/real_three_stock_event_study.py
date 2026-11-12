"""Three-stock REAL archived FinMind event-study diagnostic, NEVER portfolio backtest.

Reads only one already saved private GitHub Actions artifact; no market HTTP.
Selections are fixed and nonrandom. Patterns known by T-1, red-volume
confirmation at T close, hypothetical unfilled T+1 open to T+H close.
Raw prices are unadjusted; results are EX-POST descriptive, NOT tradable PnL.
"""
from __future__ import annotations
import argparse,csv,datetime as dt,hashlib,io,json,math,statistics
from collections import Counter
from pathlib import Path
from research_backtest.phase1 import BAR_FIELDS, EVENT_FIELDS, event_rows

RUN_ID=43159467288
GITHUB_ZIP_SHA="4366ec009942d4636a19ee8223c3102983f4773372e4332ec4309bd990ea57cd"
PINNED={
  "manifest.json":"75bd299aeb5a0e223d8696952b512f613f88ab0e0b6cb716d624919858507eb0",
  "events.csv":"7940f63aad9e4cf7100a32f882f2edd31e0d14d53fdbb7be25ef8ace567095f7",
  "qa_known_events.json":"d77d996ab4794e9885821fe8dd973e5d7823c97ab5453a08d309602fe7cc7fb1",
  "raw/2330.csv":"27cabe24b5651c3bb8684ab9f8d15a651fe753d7ff7044464f28a751d90c19a0",
  "raw/2317.csv":"6b0a2028e7b6b7b2e195301eddc73f5ecbca3ddd71a242551e881155926c9120",
  "raw/2603.csv":"efd85838a6c9f2e9398f69e6e5930b99ada9982b320db753934169e0f99e7c42",
}
TICKERS=("2330","2317","2603")
EVALUATE_FROM="2023-01-01"
HORIZONS=(1,3,5,10)
COST_FRACTION=0.0038
PATTERNS=("low_base","spring_reclaim","bullish_fvg","prior_20d_breakout",
          "prior_52w_breakout","breakout_momentum","support_resistance_flip")
BLOCKED=("full_market_backtest_enabled","investable_return_verified",
         "historical_universe_verified","corporate_actions_adjusted",
         "all_sessions_verified","historical_issuer_pit_verified")
FIELDS=("date","stock_id","features_asof","archived_event_action_risk",
        "event_t_close_confirmed","event_t_volume_class",
        *PATTERNS,*("gross_tplus1open_to_tplus"+str(h)+"close" for h in HORIZONS),
        *("cost_scenario_tplus"+str(h) for h in HORIZONS))
SUPPORT_NOTE="expost_3_selected_current_stock_sample_nonrandom_not_investable"

def digest(raw:bytes)->str:
    return hashlib.sha256(raw).hexdigest()

def mean(values):
    return sum(values)/len(values)

def classify_pre_volume(prior):
    """Seven fixture-defined thresholds; call only with bars through T-1."""
    if len(prior)<500:
        raise ValueError("Must have 500 complete prior observations")
    prev,before=prior[-1],prior[-2]
    win20=prior[-21:-1]
    win60=prior[-60:]
    win120=prior[-120:]
    win252=prior[-253:-1]
    lo120=min(x["low"] for x in win120)
    hi120=max(x["high"] for x in win120)
    lo20=min(x["low"] for x in prior[-20:])
    hi20=max(x["high"] for x in prior[-20:])
    support=min(x["low"] for x in win20)
    resistance=max(x["high"] for x in prior[-22:-2])
    ma20=mean([x["close"] for x in prior[-20:]])
    ma60=mean([x["close"] for x in win60])
    momentum5=prev["close"]/prior[-6]["close"]-1
    gap=prev["low"]/prior[-3]["high"]-1
    return {
      "low_base":bool(hi120>lo120 and hi20/lo20-1<=.12
                      and (prev["close"]-lo120)/(hi120-lo120)<=.35
                      and prev["close"]<=ma60*1.05),
      "spring_reclaim":bool(prev["low"]<support and prev["close"]>support
                             and prev["close"]>prev["open"]),
      "bullish_fvg":bool(gap>=.0025),
      "prior_20d_breakout":bool(prev["close"]>max(x["high"] for x in win20)),
      "prior_52w_breakout":bool(prev["close"]>max(x["high"] for x in win252)),
      "breakout_momentum":bool(prev["close"]>ma20>ma60 and .04<=momentum5<=.12),
      "support_resistance_flip":bool(before["close"]>resistance
                                    and .99*resistance<=prev["low"]<=1.01*resistance
                                    and prev["close"]>=resistance)
    }

def analyze_bars(ticker,bars,events,*,evaluate_from=EVALUATE_FROM):
    if len(bars)<511:
        raise ValueError("Insufficient bars for 10-observation right-censor analysis")
    if any(row["stock_id"]!=ticker for row in bars):
        raise ValueError("Wrong ticker in price series")
    if any(a["date"]>=b["date"] for a,b in zip(bars,bars[1:])):
        raise ValueError("Duplicated/unsorted source bars")
    index={bar["date"]:i for i,bar in enumerate(bars)}
    if len(events)!=len({e["date"] for e in events}):
        raise ValueError("Duplicate event dates in archived observations")
    expected=event_rows(bars,min_history=500,evaluate_from=evaluate_from)
    if set(x["date"] for x in expected)!=set(x["date"] for x in events):
        raise ValueError("Event dates not reproducible from T-1 volume and T close")
    checks={e["date"]:e for e in expected}
    outputs=[]
    for event in sorted(events,key=lambda x:x["date"]):
        day=event["date"]
        base=checks[day]
        for key in ("matched","open","close","volume_shares"):
            if str(base[key])!=str(event[key]) and (
              key=="matched" or not math.isclose(float(base[key]),float(event[key]),abs_tol=1e-7)):
                raise ValueError("Prior red-volume event content mismatched "+key)
        if event.get("action_risk") not in {"near_action","clear_in_list","unknown"}:
            raise ValueError("Unrecognized corporate-action QA status")
        i=index[day]
        if i<500 or bars[i]["date"]<evaluate_from:
            raise ValueError("Warm-up or sampling evaluation boundary leaked")
        features=classify_pre_volume(bars[:i]) # T-1 ONLY
        row={
          "date":day,"stock_id":ticker,"features_asof":bars[i-1]["date"],
          "archived_event_action_risk":event["action_risk"],
          "event_t_close_confirmed":True,"event_t_volume_class":event["matched"],
          **features,
        }
        for h in HORIZONS:
            key="gross_tplus1open_to_tplus"+str(h)+"close"
            cost_key="cost_scenario_tplus"+str(h)
            if i+h>=len(bars):
                row[key]=None
                row[cost_key]=None
            else:
                buy_open=bars[i+1]["open"]
                gross=bars[i+h]["close"]/buy_open-1
                if not math.isfinite(gross) or gross<=-1:
                    raise ValueError("Nonfinite/invalid descriptive forward gross")
                row[key]=gross
                row[cost_key]=(1+gross)*(1-COST_FRACTION)-1
        outputs.append(row)
    return outputs

def checked_file(root:Path,name:str,expected:str):
    file=root/name
    if file.is_symlink() or not file.is_file():
        raise ValueError("Missing or unsafe archived "+name)
    raw=file.read_bytes()
    if digest(raw)!=expected:
        raise ValueError("Pinned archived source SHA256 mismatch: "+name)
    return raw

def read_evidence(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Missing or symlinked prior Github evidence artifact")
    parts={name:checked_file(root,name,sha) for name,sha in PINNED.items()}
    manifest=json.loads(parts["manifest.json"].decode("utf-8"))
    if (manifest.get("phase")!="phase1_event_inventory_only"
        or manifest.get("tickers")!=list(TICKERS)
        or manifest.get("start")!="2020-01-01"
        or manifest.get("end")!="2026-11-06"
        or manifest.get("evaluate_from")!=EVALUATE_FROM
        or manifest.get("min_history")!=500
        or manifest.get("event_count")!=192
        or manifest.get("raw_prices_not_adjusted") is not True):
        raise ValueError("Fixed three-stock research selection/period changed")
    if manifest.get("sha256")!={k:v for k,v in PINNED.items() if k in (
      "events.csv","raw/2330.csv","raw/2317.csv","raw/2603.csv")}:
        raise ValueError("Archived manifest source SHA256 ledger changed")
    with io.StringIO(parts["events.csv"].decode("utf-8"),newline="") as f:
        rd=csv.DictReader(f)
        if tuple(rd.fieldnames or ())!=EVENT_FIELDS:raise ValueError("Archived event headers changed")
        events=list(rd)
    if len(events)!=192 or len({(x["stock_id"],x["date"]) for x in events})!=192:
        raise ValueError("Missing or duplicate archived events")
    by_ticker={k:[] for k in TICKERS}
    for e in events:
        if e["stock_id"] not in by_ticker:raise ValueError("Unknown event stock")
        by_ticker[e["stock_id"]].append(e)
    all_rows=[]
    qindex={x["stock_id"]:x for x in manifest["quality"]}
    for code in TICKERS:
        with io.StringIO(parts["raw/"+code+".csv"].decode("utf-8"),newline="") as f:
            rd=csv.DictReader(f)
            if tuple(rd.fieldnames or ())!=BAR_FIELDS:raise ValueError("Price headers changed")
            rows=list(rd)
        bars=[]
        for r in rows:
            try:
                dt.date.fromisoformat(r["date"])
                p={**r,**{k:float(r[k]) for k in (
                    "open","high","low","close","volume_shares","turnover_twd")}}
                prices=[p[k] for k in ("open","high","low","close")]
                if (not all(math.isfinite(v) for v in prices+[p["volume_shares"],p["turnover_twd"]])
                    or min(prices)<=0 or p["volume_shares"]<0 or p["turnover_twd"]<0
                    or p["high"]<max(p["open"],p["close"],p["low"])
                    or p["low"]>min(p["open"],p["close"],p["high"])):
                    raise ValueError("Invalid archived OHLCV")
            except (KeyError,TypeError,OverflowError):
                raise ValueError("Malformed source OHLCV row")
            bars.append(p)
        if (len(bars)!=qindex[code]["valid_rows"]
            or len(by_ticker[code])!=qindex[code]["events"]):
            raise ValueError("Archived real sample counts changed")
        all_rows.extend(analyze_bars(code,bars,by_ticker[code]))
    all_rows.sort(key=lambda r:(r["date"],r["stock_id"]))
    return all_rows,manifest

def summarize(rows):
    if len(rows)!=192:
        raise ValueError("Expected exactly 192 real event observations")
    result={}
    keys=("ALL_EVENTS",)+PATTERNS
    for name in keys:
        subset=[x for x in rows if name=="ALL_EVENTS" or x[name]]
        counts={"triggered_events":len(subset),"by_ticker":dict(sorted(Counter(x["stock_id"] for x in subset).items()))}
        for h in HORIZONS:
            k="gross_tplus1open_to_tplus"+str(h)+"close"
            vals=[x[k] for x in subset if x[k] is not None]
            counts[str(h)]={
                "observed":len(vals),"right_censored":len(subset)-len(vals),
                "mean_gross_pct":round(100*statistics.mean(vals),4) if vals else None,
                "median_gross_pct":round(100*statistics.median(vals),4) if vals else None,
                "positive_fraction":round(sum(v>0 for v in vals)/len(vals),6) if vals else None,
                "mean_cost_scenario_pct":round(100*statistics.mean(
                    (1+v)*(1-COST_FRACTION)-1 for v in vals),4) if vals else None,
            }
        result[name]=counts
    return result

def write_csv(rows):
    s=io.StringIO(newline="")
    w=csv.DictWriter(s,fieldnames=FIELDS,lineterminator="\n")
    w.writeheader()
    for row in rows:
        w.writerow({k:"" if row[k] is None else row[k] for k in FIELDS})
    return s.getvalue().encode("utf-8")

def compute(src):
    observations,prior_manifest=read_evidence(src)
    summary=summarize(observations)
    state={
      "schema_version":1,"state":"THREE_ARCHIVED_REAL_STOCKS_DESCRIPTIVE_ONLY",
      "evidence_run":RUN_ID,"input_zip_sha256":GITHUB_ZIP_SHA,
      "input_files_sha256":PINNED,
      "source":"FinMind TaiwanStockPrice (Free noncommercial historical per-code API)",
      "sample_selection":"fixed_nonrandom_2330_2317_2603",
      "dates":"2020-01-01 to 2026-11-06; signal evaluation 2023-01-01 onward",
      "observed_valid_daily_bars":sum(x["valid_rows"] for x in prior_manifest["quality"]),
      "raw_ohlcv_adjusted":False,"source_quality":prior_manifest["quality"],
      "archived_near_dividend_action_signal_events":sum(
          x["archived_event_action_risk"]=="near_action" for x in observations),
      "archived_clear_in_list_is_not_full_action_clearance":True,
      "event_count":len(observations),"patterns_known_at":"T-1",
      "event_confirmed_at":"T_close","observational_return_basis":
         "hypothetical_unfilled_Tplus1_open_to_TplusH_close_unadjusted",
      "round_trip_cost_sensitivity_fraction":COST_FRACTION,
      "cost_scenario_not_executable_pnl":True,
      "independent_market_day_calendar_verified":False,
      "statistical_independence_of_overlapping_events":False,
      "sample_represents_market":False,"causal_pattern_effect_verified":False,
      "descriptive_statistics":summary,
      **{k:False for k in BLOCKED}
    }
    return state,observations

def run(src,out):
    out.mkdir(parents=True,exist_ok=False)
    try:
        m,obs=compute(src)
        raw=write_csv(obs)
        (out/"real_three_stock_event_labels.csv").write_bytes(raw)
        m["derived_event_csv_sha256"]=digest(raw)
        m["derived_event_csv_bytes"]=len(raw)
    except (OSError,TypeError,ValueError,KeyError,IndexError,OverflowError) as exc:
        m={"schema_version":1,"state":"STOP_ERROR","reason":str(exc)[:230],
           **{k:False for k in BLOCKED}}
    (out/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return m

def verify(src,out):
    errors=[]
    try:
        reported=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        actual,obs=compute(src)
        if reported.get("state")!="THREE_ARCHIVED_REAL_STOCKS_DESCRIPTIVE_ONLY":
            errors.append("Not an approved pilot state")
        for k in BLOCKED:
            if reported.get(k) is not False:
                errors.append("Unverified full-market, trading or PIT claim "+k)
        for k,v in actual.items():
            if reported.get(k)!=v:errors.append("Independent raw-source replay mismatch "+k)
        p=out/"real_three_stock_event_labels.csv"
        if p.is_symlink() or not p.is_file():
            errors.append("Missing/symlinked derived research output")
        else:
            body=p.read_bytes()
            if (body!=write_csv(obs)
                or len(body)!=reported.get("derived_event_csv_bytes")
                or digest(body)!=reported.get("derived_event_csv_sha256")):
                errors.append("Event labels or returns not reproducible from pinned source")
    except (OSError,TypeError,ValueError,KeyError,IndexError,OverflowError):
        errors.append("Failed replay of archived three-ticker historical real prices")
    q={"status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
       "exit_code":2 if errors else 3,"errors":errors,
       "pending":["Only 3 handpicked nonrandom stocks: cannot infer whole-market pattern profitability",
                  "Ex-post unadjusted next-open/close return is not executable: unknown actual fills, limits/slippage/fees",
                  "9 signals near known dividend data; clear_in_list does not certify action-free history",
                  "2317 has a removed 2025-07-30 zero-price source row; official session/halts not fully verified",
                  "Need anti-survivorship universe, official market-day membership, corporate actions, PIT and independent out-of-sample",
                  "Seven pattern comparisons overlap and are not independent; no causal uplift or robust statistical significance"],
       "historical_universe_verified":False,
       "investable_strategy_pnl_verified":False,"full_market_backtest_enabled":False,
       "next_stage_started":False}
    (out/"quality_gate.json").write_text(json.dumps(q,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return q

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--prior",required=True,type=Path)
    p.add_argument("--out",type=Path,default=Path("real-three-stock-descriptive-output"))
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        q=verify(a.prior,a.out)
        print(json.dumps(q,ensure_ascii=False))
        raise SystemExit(q["exit_code"])
    m=run(a.prior,a.out)
    s=m.get("descriptive_statistics",{})
    print(json.dumps({"state":m.get("state"),"event_count":m.get("event_count"),
                      "summary_3_bar":{k:{"n":v["3"]["observed"],
                           "mean_gross_pct":v["3"]["mean_gross_pct"],
                           "positive_fraction":v["3"]["positive_fraction"]}
                           for k,v in s.items()},
                      "reason":m.get("reason")},ensure_ascii=False))

if __name__=="__main__":main()
