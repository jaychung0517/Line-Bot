"""Locked source-only influence audit on the eight-stock real matched comparisons.

This is exploratory sensitivity, not a historical issuer-day universe,
corporate-action adjustment, causal inference or executable strategy PnL.
No new market network calls: independently replays TWO private archives.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from research_backtest.diverse_eight_real_matched_controls import (
    compute as prior_match,
    csv_bytes as prior_csv,
    GROUPS,
    HORIZONS,
)
from research_backtest.diverse_issuer_real_source_inventory import PLAN

ORIGINAL_SOURCE_RUN = 43172586047
MATCHED_SOURCE_RUN = 43175905873
PINNED = {
    "original_manifest": "a34cc3e49c1931a024fa83482580a5af4517bd4674b628893f33540cdd49e6cf",
    "original_gate": "1a02877a3c730e20f1036a00300bcb1d28b1b14104928562aff86824d990fe00",
    "matched_manifest": "a5aa4d3de1725bd56c128ecc6fec1e0a25102b71b52e10ae5d44bc4dc96c9186",
    "matched_gate": "2fdf294285ec601f44fb5b51b9112741f46d7fb2bc0983a775375d9b243e3353",
    "matched_csv": "54c2c3b03b36f2429e8c1de1454af7ccdd114af34fa58fd414f19ede1cefbb3e",
}
GAPS = (0, 5, 10, 20)
JUMP_DIAGNOSTIC = (0.08, 0.10)
LOCKS = (
    "full_2006_2025_market_universe_verified",
    "issuer_day_ordinary_stock_identity_verified",
    "corporate_actions_adjusted",
    "historic_exchange_sessions_verified",
    "live_order_fill_and_pnl_verified",
    "volume_causal_effect_established",
    "statistical_independence_established",
)
COLUMNS = (
    "group", "stock_id", "event_day", "event_year", "matched_status",
    "matched_control_day", "source_quality_pass",
    "keep_event_gap0", "keep_event_gap5", "keep_event_gap10",
    "keep_event_gap20",
    "max_absolute_overnight_or_close_jump_tplus1_to_tplus3",
    "jump_diagnostic_8pct", "jump_diagnostic_10pct",
    "pair_difference_tplus3_pp",
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_source(root: Path, path: str, expected: str) -> bytes:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Unsafe or absent archived artifact folder")
    f = root / path
    if f.is_symlink() or not f.is_file():
        raise ValueError("Missing/symlinked pinned source: " + path)
    data = f.read_bytes()
    if digest(data) != expected:
        raise ValueError("Pinned source SHA256 changed: " + path)
    return data


def replay_prior(original: Path, matched: Path):
    source_manifest = json.loads(checked_source(
        original, "manifest.json", PINNED["original_manifest"]))
    source_gate = json.loads(checked_source(
        original, "quality_gate.json", PINNED["original_gate"]))
    old_manifest = json.loads(checked_source(
        matched, "manifest.json", PINNED["matched_manifest"]))
    old_gate = json.loads(checked_source(
        matched, "quality_gate.json", PINNED["matched_gate"]))
    old_csv = checked_source(
        matched, "eight_event_vs_no_spike_pair_ledger.csv", PINNED["matched_csv"])

    if (source_manifest.get("state") != "DIVERSIFIED_EIGHT_CODE_HISTORICAL_SOURCE_INVENTORY_ONLY"
        or source_manifest.get("summary", {}).get("events_observed") != 875
        or source_manifest.get("summary", {}).get("usable_bars_observed") != 15136
        or source_gate.get("status") != "STOP_REVIEW_REQUIRED"
        or source_gate.get("errors") != []
        or old_manifest.get("state") != "EIGHT_REAL_STOCK_NON_SPIKE_CONTROLS_EXPLORATORY_ONLY"
        or old_manifest.get("source_signal_count") != 875
        or old_manifest.get("full_market_pit_backtest_verified") is not False
        or old_gate.get("status") != "STOP_REVIEW_REQUIRED"
        or old_gate.get("errors") != []):
        raise ValueError("Archived source gate cannot authorize research replay")

    newly_computed, rows = prior_match(original)  # rechecks all original provider SHA256
    for field, expected in newly_computed.items():
        if old_manifest.get(field) != expected:
            raise ValueError("Independent 8-stock matched source replay drift: " + field)
    if (old_manifest.get("derived_csv_sha256") != digest(old_csv)
        or old_manifest.get("derived_csv_bytes") != len(old_csv)
        or old_csv != prior_csv(rows)):
        raise ValueError("Previous paired results differ from raw price replay")
    if (len(rows) != 1424
        or sum(r["group"] == "ALL_EVENTS" for r in rows) != 875):
        raise ValueError("Original event/group denominators not preserved")
    return rows, source_manifest


def bar_indexes(original: Path, source_manifest: dict):
    expected_codes = [p[0] for p in PLAN]
    source_rows = source_manifest["quality"]
    if [r["code"] for r in source_rows] != expected_codes:
        raise ValueError("Stock-code source universe was substituted")
    data = {}
    for entry in source_rows:
        code = entry["code"]
        rel = entry["derived_source_files"]["bars"]["path"]
        expected = entry["derived_source_files"]["bars"]["sha256"]
        if rel != f"normalized/{code}.csv":
            raise ValueError("Unexpected normalized bars location")
        blob = checked_source(original, rel, expected)
        reader = csv.DictReader(io.StringIO(blob.decode("utf-8"), newline=""))
        rows = list(reader)
        if len(rows) != entry["valid_price_bars"]:
            raise ValueError("Normalized observation count drifted")
        dates = [r["date"] for r in rows]
        if sorted(set(dates)) != dates:
            raise ValueError("Invalid or duplicate ticker-bar sessions")
        by_date = {date: i for i, date in enumerate(dates)}
        data[code] = (rows, by_date)
    return data


def keep_earliest_per_ticker(pairs: list[dict], data: dict, gap: int):
    """Apply globally to ALL 875 events before looking at pattern/outcomes."""
    events = sorted((r["stock_id"], r["event_day"]) for r in pairs
                    if r["group"] == "ALL_EVENTS")
    if len(events) != 875 or len(set(events)) != 875:
        raise ValueError("Original 875 source signals not individually retained")
    prev = {}
    kept = set()
    for code, day in events:
        if code not in data or day not in data[code][1]:
            raise ValueError("Source-confirmed event missing from original stock bars")
        i = data[code][1][day]
        if code not in prev or i - prev[code] > gap:
            kept.add((code, day))
            prev[code] = i
    return kept


def maximum_path_discontinuity(bars: list[dict], index: int, horizon: int = 3):
    """Flag, NEVER automatically exclude or call a corporation action.

    Diagnostic observes both overnight open/previous-close and
    close/previous-close changes along raw unadjusted T+1..T+H path.
    """
    if index + horizon >= len(bars):
        return None
    worst = 0.
    for t in range(index + 1, index + horizon + 1):
        close_prev = float(bars[t-1]["close"])
        if close_prev <= 0:
            raise ValueError("Unsafe nonpositive price in source audit")
        worst = max(worst,
                    abs(float(bars[t]["open"]) / close_prev - 1),
                    abs(float(bars[t]["close"]) / close_prev - 1))
    return worst


def summarize(rows: list[dict], gap_cohorts: dict[int, set]):
    report = {}
    for gap in GAPS:
        selected = gap_cohorts[gap]
        group_result = {}
        for group in GROUPS:
            group_rows = [r for r in rows if r["group"] == group]
            included = [r for r in group_rows
                        if (r["stock_id"], r["event_day"]) in selected]
            statuses = Counter(r["matched_status"] for r in included)
            matched = [r for r in included if r["matched_status"] == "MATCHED"]
            stats = {
                "source_group_signal_n": len(group_rows),
                "kept_group_signal_n": len(included),
                "repeats_excluded_n": len(group_rows)-len(included),
                "matched_n": len(matched),
                "no_matching_control_n": statuses["NOT_MATCHED"],
                "raw_source_qa_excluded_n": statuses["SOURCE_QUALITY_EXCLUDED"],
                "forward_action_or_censor_n": statuses["FORWARD_ACTION_OR_CENSOR"],
                "matched_by_stock": dict(sorted(Counter(r["stock_id"] for r in matched).items())),
                "matched_by_era": {
                    "HISTORIC_2006_2016": sum(int(r["event_year"]) <= 2016 for r in matched),
                    "MODERN_2020_2025": sum(2020 <= int(r["event_year"]) <= 2025 for r in matched),
                },
                "path_gap_8pct_diagnostic_n": sum(
                    r["jump_diagnostic_8pct"] is True for r in matched),
                "path_gap_10pct_diagnostic_n": sum(
                    r["jump_diagnostic_10pct"] is True for r in matched),
            }
            if sum(statuses.values()) != len(included):
                raise ValueError("Unaccounted event state after cluster selection")
            if len(included) != (stats["matched_n"]+stats["no_matching_control_n"]
                                +stats["raw_source_qa_excluded_n"]
                                +stats["forward_action_or_censor_n"]):
                raise ValueError("Cluster cohort silently omitted real observations")
            for h in HORIZONS:
                key = f"pair_difference_tplus{h}_pp"
                good = [r for r in matched if r[key] is not None]
                changes = [r[key] for r in good]
                stock_years = sorted(set(r["stock_id"]+"-"+r["event_year"] for r in good))
                stocks = sorted(set(r["stock_id"] for r in good))
                def mean(vals):
                    return round(statistics.mean(vals), 5) if vals else None
                loos_year = [mean([r[key] for r in good
                    if r["stock_id"]+"-"+r["event_year"] != one])
                    for one in stock_years]
                loos_stock = [mean([r[key] for r in good if r["stock_id"] != one])
                    for one in stocks]
                loos_year = [x for x in loos_year if x is not None]
                loos_stock = [x for x in loos_stock if x is not None]
                stats[str(h)] = {
                    "observed_matched_pairs": len(changes),
                    "missing_pair_endpoint_n": len(matched)-len(changes),
                    "mean_event_minus_control_pp": mean(changes),
                    "median_pair_difference_pp": round(statistics.median(changes),5)
                        if changes else None,
                    "fraction_pair_diff_positive": round(
                        sum(v>0 for v in changes)/len(changes),6) if changes else None,
                    "ticker_year_cluster_count": len(stock_years),
                    "ticker_count": len(stocks),
                    "leave_one_ticker_year_min_pp": min(loos_year, default=None),
                    "leave_one_ticker_year_max_pp": max(loos_year, default=None),
                    "leave_one_ticker_min_pp": min(loos_stock, default=None),
                    "leave_one_ticker_max_pp": max(loos_stock, default=None),
                }
            group_result[group] = stats
        report[str(gap)] = group_result
    return report


def normalize_matched_status(previous: dict) -> dict:
    """Prior stage calls it match_status; this ledger calls it matched_status."""
    if previous.get("match_status") not in (
            "MATCHED","NOT_MATCHED","SOURCE_QUALITY_EXCLUDED","FORWARD_ACTION_OR_CENSOR"):
        raise ValueError("Unknown previous quality/matching status")
    return {"matched_status": previous["match_status"]}


def derive(original: Path, matched: Path):
    old, source_manifest = replay_prior(original, matched)
    data = bar_indexes(original, source_manifest)
    selected = {gap:keep_earliest_per_ticker(old, data, gap) for gap in GAPS}
    ledger = []
    for item in old:
        code = item["stock_id"]
        event = (code, item["event_day"])
        discontinuity = None
        if item["match_status"] == "MATCHED":
            bars, by_date = data[code]
            both = [maximum_path_discontinuity(bars, by_date[date])
                    for date in (item["event_day"],item["reference_nonspike_day"])]
            if any(x is None for x in both):
                raise ValueError("Previously matched control has no three-observation endpoint")
            discontinuity = max(both)
        ledger.append({
            "group":item["group"],"stock_id":code,"event_day":item["event_day"],
            "event_year":item["event_year"],**normalize_matched_status(item),
            "matched_control_day":item["reference_nonspike_day"],
            "source_quality_pass":item["source_event_strict_outcome_qa"],
            **{f"keep_event_gap{gap}":event in selected[gap] for gap in GAPS},
            "max_absolute_overnight_or_close_jump_tplus1_to_tplus3":discontinuity,
            "jump_diagnostic_8pct":(discontinuity >= JUMP_DIAGNOSTIC[0])
                if discontinuity is not None else None,
            "jump_diagnostic_10pct":(discontinuity >= JUMP_DIAGNOSTIC[1])
                if discontinuity is not None else None,
            **{f"pair_difference_tplus{h}_pp":item[f"pair_difference_tplus{h}_pp"]
               for h in HORIZONS},
        })
    if len(ledger) != 1424:
        raise ValueError("Derived event cluster ledger missing some pattern groups")
    report = summarize(ledger, selected)
    return {
        "schema_version":1,
        "state":"EIGHT_REAL_MATCHED_PAIR_CLUSTER_AND_PRICE_CONTINUITY_REVIEW_ONLY",
        "original_source_run":ORIGINAL_SOURCE_RUN,
        "original_matched_run":MATCHED_SOURCE_RUN,
        "pinned_original_source_sha256":PINNED,
        "frozen_875_original_signal_codes":True,
        "previous_study_all_1424_group_events_replayed":True,
        "gap_protocol":"oldest_per_ticker_from_all_875_signals_regardless_outcome_pattern_match",
        "gaps_stock_observations":list(GAPS),
        "jump_diagnostic_threshold_fraction":list(JUMP_DIAGNOSTIC),
        "jump_diagnostic_does_not_prove_or_refute_corporate_action":True,
        "did_not_rematch_earlier_nonspike_controls":True,
        "gaps_and_tests_exploratory_not_unseen_forward_sample":True,
        "leave_one_cluster_out_is_influence_only_not_confidence_interval":True,
        "all_prices_unadjusted":True,
        "results":report,
        "cohort_sizes":{str(g):len(selected[g]) for g in GAPS},
        **{key:False for key in LOCKS},
    }, ledger


def csv_body(rows):
    out=io.StringIO(newline="")
    fields=COLUMNS+tuple(f"pair_difference_tplus{h}_pp" for h in HORIZONS)
    writer=csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k:("" if r[k] is None else r[k]) for k in fields})
    return out.getvalue().encode("utf-8")


def run(original:Path, matched:Path, output:Path):
    output.mkdir(parents=True,exist_ok=False)
    try:
        manifest,rows=derive(original,matched)
        data=csv_body(rows)
        (output/"eight_real_cluster_influence_ledger.csv").write_bytes(data)
        manifest["derived_ledger_sha256"]=digest(data)
        manifest["derived_ledger_bytes"]=len(data)
    except (ValueError,TypeError,OSError,KeyError,IndexError,OverflowError) as e:
        manifest={"schema_version":1,"state":"STOP_ERROR","reason":str(e)[:230],
                  **{k:False for k in LOCKS}}
    (output/"manifest.json").write_text(json.dumps(
        manifest,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return manifest


def verify(original:Path,matched:Path,output:Path):
    errors=[]
    try:
        observed=json.loads((output/"manifest.json").read_text(encoding="utf-8"))
        expected,rows=derive(original,matched)
        if observed.get("state") != expected["state"]:
            errors.append("Unexpected research state")
        for key in LOCKS:
            if observed.get(key) is not False:
                errors.append("Unsupported full-market/PIT/causal claim "+key)
        for key, value in expected.items():
            if observed.get(key) != value:
                errors.append("Original full source replay mismatch "+key)
        path=output/"eight_real_cluster_influence_ledger.csv"
        if path.is_symlink() or not path.is_file():
            errors.append("Missing/symlinked source-derived audit ledger")
        else:
            raw=path.read_bytes()
            if (raw!=csv_body(rows) or len(raw)!=observed.get("derived_ledger_bytes")
                or digest(raw)!=observed.get("derived_ledger_sha256")):
                errors.append("Source-derived audit ledger changed")
    except (ValueError,TypeError,OSError,KeyError,IndexError,OverflowError):
        errors.append("Original source or matched reference does not independently replay")
    verdict={
        "status":"STOP_ERROR" if errors else "STOP_REVIEW_REQUIRED",
        "exit_code":2 if errors else 3,"errors":errors,
        "pending":[
            "Only 8 deliberately selected historical ticker codes, not whole TWSE/TPEx 2006-2025",
            "Historic issuer-day registration, ordinary shares, delisting sessions and true market membership unverified",
            "Gap 5/10/20 and jump 8/10pct are exploratory diagnostics, NOT strategy optimization",
            "Zero exceptional jump flags does NOT certify company actions, dividends, rights or adjusted total returns",
            "Controls were retrospective and future-dated control matching is not an executable decision rule",
            "Ticker/year leave-one-out is influence, NOT cluster-robust statistical significance or confidence interval",
            "No validated stock/sector market baseline, fully independent out-of-sample, or real fill-aware net strategy PnL",
        ],
        "full_market_backtest_enabled":False,
        "can_promote_to_production_scanner":False,
    }
    (output/"quality_gate.json").write_text(json.dumps(
        verdict,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return verdict


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--original",required=True,type=Path)
    p.add_argument("--matched",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify:
        gate=verify(a.original,a.matched,a.out)
        print(json.dumps(gate,ensure_ascii=False))
        raise SystemExit(gate["exit_code"])
    m=run(a.original,a.matched,a.out)
    print(json.dumps({
        "state":m.get("state"),"cohort_sizes":m.get("cohort_sizes"),
        "T3_group_summary":{
            g:{name:{
                "matched":v["matched_n"],
                "mean_pp":v["3"]["mean_event_minus_control_pp"],
                "8pct_jump_n":v["path_gap_8pct_diagnostic_n"],
                "10pct_jump_n":v["path_gap_10pct_diagnostic_n"],
                "loo_ticker_year_min_pp":v["3"]["leave_one_ticker_year_min_pp"],
                "loo_ticker_year_max_pp":v["3"]["leave_one_ticker_year_max_pp"],
            } for name,v in groups.items()
                if name in ("ALL_EVENTS","prior_20d_breakout","prior_52w_breakout","breakout_momentum")}
            for g,groups in m.get("results",{}).items()},
        "reason":m.get("reason")},ensure_ascii=False))


if __name__=="__main__":
    main()
