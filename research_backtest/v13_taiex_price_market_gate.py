"""Independent *research-only* TAIEX official source gate -> market EMA filters.

FinMind TAIEX 5s source daily candidates and issuer-level exploratory simulation
have already been archived privately. This module does not download from TWSE
or access brokers. The operator must supply a separately retrieved,
rights-cleared official exchange daily close export and SHA manifest.
No official export == no FORMAL market-filter performance.

Usage:
 python -m research_backtest.v13_taiex_price_market_gate \
   --candidate-csv taiex_spot_1330_daily_CANDIDATES_NOT_OFFICIAL.csv \
   --official-csv official_202109_202611_daily_spot.csv \
   --official-manifest official_SHA_evidence.json \
   --simulation-csv owner_private_e0_e4_all_events.csv --out result_dir

Only the canonical all-day accepted source triggers filtering. Historical
stock industry PIT / portfolio execution gates remain separate.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import pandas as pd


MAIN_MODES = (
    "E0_EMA5", "E0_EMA10", "E1_EMA5", "E1_EMA10",
    "E2_EMA5", "E2_EMA10", "E3_EMA5", "E3_EMA10", "E4_NONE"
)
CONTROLS = ("E3_LEGACY_EMA5", "E3_LEGACY_EMA10")
REQUIRED_COLUMNS = ("date", "code", "mode", "status", "net_R")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def accepted_market_daily(candidate: pd.DataFrame, official: pd.DataFrame,
                          manifest: dict, official_bytes_sha: str,
                          *, expected_days: int = 1262) -> pd.DataFrame:
    """Fail closed on any missing/extra session or official CLOSE disagreement.

    Official calendar must be independent of the FinMind candidate day list;
    a manifest alone does not substantiate a license, issuer or provenance.
    """
    if manifest.get("independent_provider") != "TWSE_OFFICIAL_OR_AUTHORIZED_EXPORT":
        raise ValueError("Independent TWSE source rights/provenance not accepted")
    if manifest.get("official_original_bytes_sha256") != official_bytes_sha:
        raise ValueError("Official original source file SHA mismatch")
    if not manifest.get("manually_verified_rights_and_source"):
        raise ValueError("Official source rights not signed off")
    if not manifest.get("official_calendar_independently_verified"):
        raise ValueError("Cannot promote an unverified vendor holiday calendar")
    if set(("date","taiex_1330_close_candidate")) - set(candidate.columns):
        raise ValueError("FinMind candidate columns missing")
    if set(("date","official_spot_close","source_id")) - set(official.columns):
        raise ValueError("Official daily export columns missing")
    c=candidate[["date","taiex_1330_close_candidate"]].copy()
    o=official[["date","official_spot_close","source_id"]].copy()
    for x in (c,o):
        if x["date"].isna().any() or x["date"].duplicated().any():
            raise ValueError("Duplicate/missing trading dates")
        d=pd.to_datetime(x["date"],format="%Y-%m-%d",errors="raise")
        if d.isna().any():
            raise ValueError("Bad market session date")
    if (len(c)!=expected_days or len(o)!=expected_days or
            set(c["date"])!=set(o["date"])):
        raise ValueError("Official vs vendor trading-day cardinality/calendar mismatch")
    if not c["date"].min().startswith("2021-09") or c["date"].max()!="2026-11-13":
        if expected_days == 1262:
            raise ValueError("Expected 2021 warmup and 2026 final cut-off absent")
    out=c.merge(o,on="date",how="inner",validate="one_to_one").sort_values("date")
    out["close"]=pd.to_numeric(out["taiex_1330_close_candidate"],errors="coerce")
    out["official_spot_close"]=pd.to_numeric(out["official_spot_close"],errors="coerce")
    if (out["close"].isna().any() or out["official_spot_close"].isna().any() or
            out["source_id"].isna().any() or (out["source_id"].astype(str).str.strip()=="").any() or
            (out[["close","official_spot_close"]]<=0).any().any()):
        raise ValueError("Official or vendor close missing or invalid")
    out["abs_diff"]=(out["close"]-out["official_spot_close"]).abs()
    if (out["abs_diff"]>0.02+1e-9).any():
        raise ValueError("Official spot close mismatch on one or more days")
    # The only two valid clocks: market T close, then T+1 entry evaluation.
    for n in (5,10,20):
        out[f"ema{n}"]=out["close"].ewm(span=n,adjust=False,min_periods=n).mean()
        out[f"market_gt_ema{n}"]=(out["close"]>out[f"ema{n}"])
    return out


def filter_exploratory_completed_only(market: pd.DataFrame,
                                      simulations: pd.DataFrame) -> pd.DataFrame:
    """Computes descriptive completed-exit mean net R, not portfolio PnL."""
    if set(REQUIRED_COLUMNS)-set(simulations.columns):
        raise ValueError("Missing previous private derived event fields")
    if simulations.duplicated(["date","code","mode"]).any():
        raise ValueError("Duplicate code/T/mode event")
    if set(simulations["mode"]) - set(MAIN_MODES+CONTROLS):
        raise ValueError("Unknown exit mode, do not silently drop")
    x=simulations.merge(market[["date","market_gt_ema5","market_gt_ema10",
                                "market_gt_ema20"]],on="date",how="left",
                        validate="many_to_one",indicator=True)
    if not (x["_merge"]=="both").all():
        raise ValueError("Market T index missing on one or more signal dates")
    x["net_R"]=pd.to_numeric(x["net_R"],errors="coerce")
    if x.loc[x["status"].ne("EXIT_SIMULATED"),"net_R"].notna().any():
        raise ValueError("R placed in a NO_ENTRY/INVALID/CENSORED row")
    x["year"]=x["date"].str.slice(0,4)
    rows=[]
    for year in ("ALL","2022","2023","2024","2025","2026"):
        d=x if year=="ALL" else x[x["year"]==year]
        for mode in MAIN_MODES+CONTROLS:
            p=d[d["mode"]==mode]
            for label,col in (("NO_FILTER",None),("GT_EMA5","market_gt_ema5"),
                              ("GT_EMA10","market_gt_ema10"),("GT_EMA20","market_gt_ema20")):
                y=p if col is None else p[p[col]]
                filled=y[y["status"]=="EXIT_SIMULATED"]
                rows.append({
                    "year":year,"mode":mode,"filter":label,"candidate_signal_count":len(y),
                    "exited_count":len(filled),
                    "no_entry_count":int((y.status=="NO_ENTRY").sum()),
                    "right_censored_count":int((y.status=="RIGHT_CENSORED").sum()),
                    "completed_only_mean_net_R":filled.net_R.mean(),
                    "complete_population_expected_R":None,
                    "portfolio_cash_PnL_verified":False,
                    "industry_PIT_verified":False})
    return pd.DataFrame(rows)


def main():
    p=argparse.ArgumentParser()
    for arg in ("candidate-csv","official-csv","official-manifest","simulation-csv","out"):
        p.add_argument("--"+arg,required=True,type=Path)
    a=p.parse_args()
    manifest=json.loads(a.official_manifest.read_bytes())
    raw_sha=_sha(a.official_csv)
    market=accepted_market_daily(pd.read_csv(a.candidate_csv),
        pd.read_csv(a.official_csv),manifest,raw_sha)
    sims=pd.read_csv(a.simulation_csv,dtype={"code":str,"date":str},low_memory=False)
    result=filter_exploratory_completed_only(market,sims)
    if a.out.exists():
        raise ValueError("Refusing overwrite of an existing accepted-source research run")
    a.out.mkdir(parents=True)
    market.to_csv(a.out/"TWSE_ACCEPTED_TAIEX_SPOT_DAY_EMA.csv",index=False)
    result.to_csv(a.out/"MARKET_FILTER_E0_E4_DESCRIPTIVE_RESULTS.csv",index=False)
    (a.out/"source_gate.json").write_text(json.dumps({
        "market_source_official_accepted":True,
        "official_file_sha256":raw_sha,
        "T_day_lookahead":False,
        "source_daily_rows":len(market),
        "finished_only_not_portfolio":True,
        "scanner_and_LINE_unchanged":True,
    },indent=2))
    print("SOURCE_ACCEPTED -> MARKET_FILTER_COMPUTED",len(market),len(result))


if __name__=="__main__":
    main()
