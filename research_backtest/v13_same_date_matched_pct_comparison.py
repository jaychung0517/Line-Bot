"""Research-only same-date matched net-percent contrast for V1.3 stock patterns.

Input is a normalized owner-private event table with OLD fee/tax modeled
net % for EXIT_SIMULATED and null for all other outcomes. Do NOT use net_R
to rank, fill unknown returns with zero, infer exact E3 legs, or call this
true OOS, official TAIEX-PIT acceptance, or real-portfolio money returns.

Controls must share the exact T date, stock EMA20 side, volume band and
candidate market regime. Candidate flags come from T-1 and earlier.
No API requests, writes, source collection, live trading or secrets.
"""
from __future__ import annotations
import argparse
import json
from math import ceil
from pathlib import Path
from typing import Mapping
import numpy as np
import pandas as pd

CANDIDATE_SPECS: dict[str, dict] = {
    "A": {
        "features": ("pre_low_base_120", "pre_close_above_ma20",
                     "pre_inside_day", "pre_5day_return_negative"),
        "stock_above_ema20": True, "vol_min": 2.0, "vol_max": 3.0,
        "market_flag": "market_ema20_gt_plus1pct",
        "prior_selected_signals": 135, "prior_selected_closed": 100,
    },
    "B": {
        "features": ("pre_low_base_120", "pre_tight_range_5v20",
                     "pre_previously_bullish_k"),
        "stock_above_ema20": False, "vol_min": 3.0, "vol_max": 5.0,
        "market_flag": "market_gt_ema5",
        "prior_selected_signals": 128, "prior_selected_closed": 78,
    },
}
CORE = ("date", "code", "status", "netpct", "EMA20_distance_pct",
        "volume_ratio")


def validate_legacy_percent_events(events: pd.DataFrame) -> None:
    """Denominator and quote discipline; never silently zero-fill unknowns."""
    needed = set(CORE)
    for spec in CANDIDATE_SPECS.values():
        needed.update(spec["features"])
        needed.add(spec["market_flag"])
    missing = needed - set(events.columns)
    if missing:
        raise ValueError("Missing required T-1 features/market columns: " + ",".join(sorted(missing)))
    if any(c in events.columns for c in ("R", "net_R")):
        raise ValueError("R is prohibited from normalized percentage comparison input")
    if events[["date", "code"]].isna().any().any() or events[["date","code"]].duplicated().any():
        raise ValueError("Duplicated or missing stock/T event identity")
    if events["date"].astype(str).str.match(r"^\d{4}-\d{2}-\d{2}$").all() is not True:
        raise ValueError("Invalid T date")
    status = events["status"].eq("EXIT_SIMULATED")
    pct = pd.to_numeric(events["netpct"], errors="coerce")
    if pct[status].isna().any() or not np.isfinite(pct[status]).all():
        raise ValueError("Completed events need finite modeled net percent")
    if pct[~status].notna().any():
        raise ValueError("No-entry, unknown or right-censored outcomes MUST be null")
    for c in ("EMA20_distance_pct", "volume_ratio"):
        values = pd.to_numeric(events[c], errors="coerce")
        if values.isna().any() or not np.isfinite(values).all():
            raise ValueError("Market/volume warmup or price unknown")
    if (events["volume_ratio"] < 0).any():
        raise ValueError("Invalid volume ratio")
    for spec in CANDIDATE_SPECS.values():
        for k in spec["features"] + (spec["market_flag"],):
            if not events[k].dropna().isin((True,False,0,1)).all():
                raise ValueError("Invalid tri-state feature flag " + k)
    if events["date"].min() < "2022-01-01" or events["date"].max() >= "2025-11-13":
        raise ValueError("This posthoc 22-feature cohort is NOT the newer 2025-26 source")


def date_cluster_year_stratified_ci(events: pd.DataFrame, *, n=2000, seed=20261120) -> list[float] | None:
    """Resample whole T-date clusters within each historical calendar year."""
    if events.empty:
        return None
    if n < 100:
        raise ValueError("At least 100 resamples for audit")
    a = events.assign(year=events["date"].str[:4]).groupby(["year", "date"])[
        "delta_pctpt"].agg(["sum", "count"])
    groups = [y[["sum", "count"]].to_numpy() for _,y in a.groupby(level=0)]
    rng = np.random.default_rng(seed)
    out = np.empty(n)
    for i in range(n):
        s=0.0; ct=0
        for arr in groups:
            sample = arr[rng.integers(0,len(arr),len(arr))]
            s += float(sample[:,0].sum())
            ct += int(sample[:,1].sum())
        out[i] = s/ct
    return [float(x) for x in np.quantile(out,[.025,.975])]


def compare_to_samedate_controls(events: pd.DataFrame, candidate: str,
                                 *, bootstrap_n=2000) -> tuple[dict, pd.DataFrame]:
    """Contrast completed candidate events with noncandidate completed peers.

    Same-date pool = identical T, EMA20 side and volume bin, with the
    market flag TRUE for that date. Excludes all candidate signals from
    controls. Does not pretend matched completed subset is full portfolio.
    """
    validate_legacy_percent_events(events)
    if candidate not in CANDIDATE_SPECS:
        raise ValueError("Unknown preregistered candidate")
    spec=CANDIDATE_SPECS[candidate]
    context=(events["EMA20_distance_pct"].gt(0).eq(spec["stock_above_ema20"]) &
             events["volume_ratio"].ge(spec["vol_min"]) &
             events["volume_ratio"].lt(spec["vol_max"]) &
             events[spec["market_flag"]].eq(True))
    treatment = context.copy()
    for c in spec["features"]:
        treatment &= events[c].eq(True)
    selected = events.loc[treatment].copy()
    closed = selected["status"].eq("EXIT_SIMULATED")
    peer = events.loc[context & (~treatment) & events["status"].eq("EXIT_SIMULATED")]
    bydate = peer.groupby("date").agg(peer_mean=("netpct", "mean"),peer_n=("netpct","size"))
    case = selected.loc[closed, ["date","code","netpct"]].join(bydate, on="date")
    case["delta_pctpt"] = case["netpct"] - case["peer_mean"]
    paired=case.dropna(subset=["delta_pctpt"]).copy()
    size=len(paired)
    cutoff=ceil(size*.05) if size else 0
    trimmed=paired.sort_values("netpct").iloc[:size-cutoff] if cutoff<size else paired.iloc[:0]
    byyear=[]
    for year,cohort in selected.groupby(selected["date"].str[:4]):
        c = cohort[cohort["status"].eq("EXIT_SIMULATED")]
        m = paired[paired["date"].str[:4].eq(year)]
        byyear.append({"year":year, "signals":len(cohort),"completed":len(c),
                       "matched_completed":len(m),
                       "completed_mean_pct":float(c.netpct.mean()) if len(c) else None,
                       "same_date_delta_pctpt":float(m.delta_pctpt.mean()) if len(m) else None})
    report={
        "candidate":candidate,"signals":len(selected),"completed":int(closed.sum()),
        "unclosed_not_zero":int((~closed).sum()),
        "matched_completed":size,"unmatched_completed":int(closed.sum())-size,
        "signal_days":int(selected.date.nunique()),
        "matched_days":int(paired.date.nunique()),
        "completed_old_equivalent_mean_pct":float(case.netpct.mean()) if len(case) else None,
        "completed_old_equivalent_median_pct":float(case.netpct.median()) if len(case) else None,
        "same_date_peer_closed_mean_pct":float(paired.peer_mean.mean()) if size else None,
        "matched_delta_pctpt":float(paired.delta_pctpt.mean()) if size else None,
        "matched_delta_date_cluster_bootstrap_ci95":date_cluster_year_stratified_ci(
            paired, n=bootstrap_n, seed=20261120+ord(candidate)),
        "matched_delta_after_excluding_top5pct_winners_pctpt":(
            float(trimmed.delta_pctpt.mean()) if len(trimmed) else None),
        "completed_candidate_after_excluding_top5pct_winners_pct":(
            float(trimmed.netpct.mean()) if len(trimmed) else None),
        "annual_descriptive_only":byyear,
        "benchmark_source":"CANDIDATE_TAIEX_PRICE_NOT_OFFICIALLY_VERIFIED",
        "source_years_already_posthoc_seen":True,
        "not_randomized_not_independent_OOS":True,
        "issuer_PIT_accepted":False,"cash_portfolio_verified":False,
        "confirmed_profitable_longterm_strategy":False,
        "ranking_basis":"LEGACY_FEE_TAX_MODELED_NET_PERCENT_NOT_R",
    }
    return report, paired


def main() -> None:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--normalized-events-csv",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--bootstrap",type=int,default=2000)
    args=p.parse_args()
    if args.out.exists():
        raise FileExistsError("Refuse to overwrite prior research result")
    frame=pd.read_csv(args.normalized_events_csv, dtype={"code":str,"date":str})
    results={}
    for c in CANDIDATE_SPECS:
        result, matched=compare_to_samedate_controls(frame,c,bootstrap_n=args.bootstrap)
        results[c]=result
    args.out.mkdir(parents=True)
    (args.out/"matched_net_percent_A_B.json").write_text(
        json.dumps(results,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(results,ensure_ascii=False))


if __name__ == "__main__":
    main()
