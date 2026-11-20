"""Fail-closed percentage-first validation of posthoc 73 x 11 exit combinations.

Accepts privately SHA-audited, source-normalized aggregate rows from the
old modeled after-cost net-percent replay. An event-set SHA fingerprint
is used to collapse duplicate conditional patterns. This is NOT a way
to prove long-term alpha, official issuer PIT, or real staged E3 fills.

Never uses R or R-based sorting; no networking, trading, or private prices
committed to GitHub. Missing/censored events are counted but NEVER set to 0%.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

MODES = frozenset((
    "E0_EMA5","E0_EMA10","E1_EMA5","E1_EMA10",
    "E2_EMA5","E2_EMA10","E3_EMA5","E3_EMA10",
    "E4_NONE","E3_LEGACY_EMA5","E3_LEGACY_EMA10",
))
FIELDS = frozenset((
    "candidate_id", "signal_cohort_sha256", "feature_count",
    "feature_ids", "market_state", "stockpos", "volume_band", "mode",
    "signals", "completed", "censored_or_nonentry", "completion_pct",
    "mean_completed_old_model_net_pct", "median_completed_old_model_net_pct",
    "after_drop_top5pct_gains_mean_net_pct", "after_drop_top10pct_gains_mean_net_pct",
    "min_year_completed_net_pct", "all4_year_means_positive",
    "min_annual_closed", "strict_eligible_for_exploratory_ranking",
    "status_EXIT_SIMULATED", "status_NO_ENTRY", "status_INVALID_STRUCTURE",
    "status_INELIGIBLE_TARGET", "status_RIGHT_CENSORED",
    "E3_legs_verified", "formal_PIT_or_OOS_accepted", "source_status",
))
ANNUAL_FIELDS = frozenset((
    "candidate_id", "signal_cohort_sha256", "mode", "year",
    "signals", "closed", "mean_completed_old_model_net_pct",
))
SOURCE_STATUS = "LEGACY_MODELED_PCT_POSTHOC_ONLY_NOT_CASH"


def read_csv(path: Path, required: frozenset) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fp:
        rows = csv.DictReader(fp)
        cols = set(rows.fieldnames or ())
        if not required.issubset(cols):
            raise ValueError("Missing model percent, event identity or year audit field")
        if "R" in cols or "net_R" in cols:
            raise ValueError("R is forbidden from profit ranking inputs")
        return list(rows)


def _int(value, name):
    try:
        result = int(value)
    except (TypeError,ValueError,OverflowError) as err:
        raise ValueError("Invalid integer field " + name) from err
    if result < 0:
        raise ValueError("Negative integer field " + name)
    return result


def _num(value, name):
    try:
        n = float(value)
    except (ValueError,TypeError,OverflowError) as err:
        raise ValueError("Missing modeled net percent " + name) from err
    if not math.isfinite(n):
        raise ValueError("Nonfinite modeled net percent " + name)
    return n


def _bool(value, name):
    if str(value) not in ("True","False"):
        raise ValueError("Invalid boolean field " + name)
    return str(value) == "True"


def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda:f.read(1<<20),b""):
            h.update(part)
    return h.hexdigest()


def audit_exit_percent_matrix(matrix_csv: Path, annual_csv: Path) -> tuple[dict,list[dict]]:
    combos=read_csv(matrix_csv,FIELDS)
    annual=read_csv(annual_csv,ANNUAL_FIELDS)
    if not combos:
        raise ValueError("Empty exit matrix")
    annual_by_key=defaultdict(dict)
    for row in annual:
        k=(row["candidate_id"],row["mode"])
        year=_int(row["year"],"year")
        if year not in (2022,2023,2024,2025) or year in annual_by_key[k]:
            raise ValueError("Duplicate or unsupported annual source date")
        annual_by_key[k][year]=row
    modes_by_candidate=defaultdict(set)
    identity_by_candidate={}
    seen=set()
    accepted=[]
    for r in combos:
        cid=_int(r["candidate_id"],"candidate_id")
        mode=r["mode"]
        sig=r["signal_cohort_sha256"]
        if (not isinstance(sig,str) or len(sig)!=64 or
                any(ch not in "0123456789abcdef" for ch in sig)):
            raise ValueError("Missing full SHA256 of exact stock/session cohort")
        if mode not in MODES or (cid,mode) in seen:
            raise ValueError("Duplicate or unknown exit mode identity")
        seen.add((cid,mode))
        modes_by_candidate[cid].add(mode)
        if cid in identity_by_candidate and identity_by_candidate[cid]!=sig:
            raise ValueError("Same candidate points to different underlying event sets")
        identity_by_candidate[cid]=sig
        n=_int(r["signals"],"signals")
        c=_int(r["completed"],"completed")
        hidden=_int(r["censored_or_nonentry"],"censored_or_nonentry")
        if n!=c+hidden or c>n:
            raise ValueError("Missing/nontrade/unknown event denominator mismatch")
        statuses={name:_int(r["status_"+name],"status_"+name) for name in (
            "EXIT_SIMULATED","NO_ENTRY","INVALID_STRUCTURE",
            "INELIGIBLE_TARGET","RIGHT_CENSORED")}
        if sum(statuses.values())!=n or statuses["EXIT_SIMULATED"]!=c or (
                sum(v for name,v in statuses.items() if name!="EXIT_SIMULATED")!=hidden):
            raise ValueError("Explicit exit, ineligible, no-entry and censor status counts disagree")
        rate=_num(r["completion_pct"],"completion_pct")
        if abs(rate-100*c/n)>0.0001:
            raise ValueError("False completed-only coverage fraction")
        if r["source_status"]!=SOURCE_STATUS or _bool(r["formal_PIT_or_OOS_accepted"],"acceptance"):
            raise ValueError("Untrusted official-PIT/OOS or execution certification")
        if _bool(r["E3_legs_verified"],"E3 legs"):
            raise ValueError("This legacy source has no individually verified E3 legs")
        if not (1<=_int(r["feature_count"],"feature_count")<=4):
            raise ValueError("Invalid feature cardinality")
        years=annual_by_key.get((r["candidate_id"],mode),{})
        if set(years)!={2022,2023,2024,2025}:
            raise ValueError("Missing yearly signal or closed count")
        ny=sum(_int(v["signals"],"signals_year") for v in years.values())
        cy=sum(_int(v["closed"],"closed_year") for v in years.values())
        if ny!=n or cy!=c:
            raise ValueError("Yearly signals/exits do not reconcile")
        for v in years.values():
            if v["signal_cohort_sha256"]!=sig or v["mode"]!=mode:
                raise ValueError("Annual event cohort SHA mismatches aggregate")
        mean=_num(r["mean_completed_old_model_net_pct"],"mean")
        p50=_num(r["median_completed_old_model_net_pct"],"median")
        five=_num(r["after_drop_top5pct_gains_mean_net_pct"],"top5")
        ten=_num(r["after_drop_top10pct_gains_mean_net_pct"],"top10")
        if ten>five+1e-8 or five>mean+1e-8:
            raise ValueError("Top-tail ablation cannot improve average after removing winners")
        annual_means=[]
        wsum=0.
        yclosed=[]
        for yr,v in sorted(years.items()):
            nc=_int(v["closed"],"closed_year")
            ns=_int(v["signals"],"signals_year")
            if nc>ns:
                raise ValueError("Yearly completed exceeds signals")
            yclosed.append(nc)
            if nc:
                p=_num(v["mean_completed_old_model_net_pct"],"year net percent")
                annual_means.append(p)
                wsum+=p*nc
            else:
                annual_means.append(None)
        if c==0 or abs(wsum/c-mean)>1e-5:
            raise ValueError("Weighted yearly net percentage inconsistent")
        year_min=min(v for v in annual_means if v is not None)
        if abs(year_min-_num(r["min_year_completed_net_pct"],"min year"))>1e-5:
            raise ValueError("Minimum annual completed return inconsistent")
        all4=all(v is not None and v>0 for v in annual_means)
        if _bool(r["all4_year_means_positive"],"all4")!=all4:
            raise ValueError("Four-year positivity source cannot be trusted")
        minclosed=min(yclosed)
        if minclosed!=_int(r["min_annual_closed"],"min_annual_closed"):
            raise ValueError("Minimum annual sample mismatch")
        eligible=c>=60 and minclosed>=10
        if _bool(r["strict_eligible_for_exploratory_ranking"],"eligible")!=eligible:
            raise ValueError("Historic sample coverage flag inconsistent")
        accepted.append({
            "candidate_id":cid,"signal_cohort_sha256":sig,
            "feature_count":int(r["feature_count"]),"feature_ids":r["feature_ids"],
            "market_state":r["market_state"],"stockpos":r["stockpos"],
            "volume_band":r["volume_band"],"mode":mode,
            "signals":n,"completed":c,"completed_pct":rate,
            "not_completed_including_nonentry":hidden,
            "invalid_structure":statuses["INVALID_STRUCTURE"],
            "no_entry":statuses["NO_ENTRY"],
            "ineligible_target":statuses["INELIGIBLE_TARGET"],
            "right_censored":statuses["RIGHT_CENSORED"],
            "entered_modeled_trades":c+statuses["RIGHT_CENSORED"],
            "mean_net_pct_closed":mean,"median_net_pct_closed":p50,
            "drop5pct_net_pct_closed":five,"drop10pct_net_pct_closed":ten,
            "year_min_net_pct_closed":year_min,"all4_years_positive":all4,
            "year_min_closed":minclosed,"eligible":eligible,
            "e3_staged_fills_verified":False,"independent_oos_verified":False,
        })
    if len(annual_by_key)!=len(seen) or any(m!=MODES for m in modes_by_candidate.values()):
        raise ValueError("Missing annual matrix or any of eleven exit modes")
    # Collapse duplicate signal/mode rankings: different feature expressions can
    # address exactly the same code/date membership in historic sample.
    unique={}
    for r in accepted:
        k=(r["signal_cohort_sha256"],r["mode"])
        if k in unique:
            prev=unique[k]
            # Exact membership => exact outcome metrics for fixed mode.
            if (r["signals"],r["completed"],r["mean_net_pct_closed"],r["drop5pct_net_pct_closed"])!=(
                prev["signals"],prev["completed"],prev["mean_net_pct_closed"],prev["drop5pct_net_pct_closed"]):
                raise ValueError("Duplicate stock/session set with contradictory net outcomes")
            if (r["feature_count"],r["candidate_id"]) >= (prev["feature_count"],prev["candidate_id"]):
                continue
        unique[k]=r
    collapsed=list(unique.values())
    eligible=[r for r in collapsed if r["eligible"]]
    four=[r for r in eligible if r["all4_years_positive"]]
    tail5=[r for r in four if r["drop5pct_net_pct_closed"]>0]
    tail10=[r for r in tail5 if r["drop10pct_net_pct_closed"]>0]
    priority=[
        r for r in tail5 if r["completed_pct"]>=50
        and r["mode"] in ("E0_EMA5","E0_EMA10","E1_EMA5","E1_EMA10")
    ]
    priority.sort(key=lambda r:(-r["drop5pct_net_pct_closed"],-r["completed_pct"],-r["year_min_net_pct_closed"]))
    report={
        "matrix_sha256":sha256(matrix_csv),
        "annual_sha256":sha256(annual_csv),
        "historic_legacy_signal_mode_rows":len(accepted),
        "source_distinct_candidate_expressions":len(modes_by_candidate),
        "distinct_exact_signal_sets":len(set(identity_by_candidate.values())),
        "distinct_signal_set_x_mode_comparisons":len(collapsed),
        "sample_eligible_mode_comparisons":len(eligible),
        "all4_positive_comparisons":len(four),
        "all4_positive_and_after_drop_top5":len(tail5),
        "all4_positive_and_after_drop_top10":len(tail10),
        "top10_survivor_distinct_signal_sets":len(set(r["signal_cohort_sha256"] for r in tail10)),
        "top10_survivor_exit_modes":sorted(set(r["mode"] for r in tail10)),
        "at_least_50pct_complete_simple_exit_tail5_candidates":len(priority),
        "official_issuer_and_market_PIT_verified":False,
        "E3_actual_staged_execution_verified":False,
        "independent_OOS_verified":False,
        "proven_stable_profitable_strategy":False,
        "return_metric":"OLD_MODELED_NET_PCT_CLOSED_ONLY_NO_R",
        "warning":"Differentiate NO_ENTRY/INELIGIBLE_TARGET from RIGHT_CENSORED; never treat 2025pre as independent OOS",
    }
    return report,priority


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode-summary",type=Path,required=True)
    p.add_argument("--annual-summary",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    if args.out.exists():
        raise FileExistsError("No overwrite of previous source-audited results")
    report,priority=audit_exit_percent_matrix(args.mode_summary,args.annual_summary)
    args.out.mkdir(parents=True)
    (args.out/"pct_mode_dependence_audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (args.out/"simple_pct_first_priority_only.json").write_text(json.dumps(priority,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
