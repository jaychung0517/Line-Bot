"""Source-safe sensitivity of real archived gross matched returns to 23 Saturdays.

Exactly 2 preexisting GitHub PRIVATE derived archives, exact ZIP/CSV SHA,
zero market data provider HTTP, zero user credentials. This NEVER estimates
adjusted fillable after-cost net PnL or a verified market-wide pattern edge.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import statistics
from pathlib import Path

from research_backtest.historic_sixteen_outlier_robustness import (
    archive as verified_paired_archive, trimmed_10pct, loo_range,
)
from research_backtest.historic16_pattern_saturday_source_risk import (
    SATURDAY_ZIP_SHA, PATTERN_ZIP_SHA, SATURDAY_ARTIFACT_ID, PATTERN_ARTIFACT_ID,
    SATURDAY_EVENTS, ORIGINAL_EVENTS, EXPECTED_PAIR_ROWS, EXPECTED_SENSITIVE_EVENTS,
    open_pinned, decode_csv, truth, key as original_key, canonical, sha,
)
from research_backtest.historic_exit_sixteen_tminus1_controls import (
    GROUPS, cluster_keep,
)

STATE = "HISTORIC16_FROZEN_MATCHED_GROSS_T1_3_5_SATURDAY_AND_CLUSTER_SENSITIVITY_V1"
SATURDAY_PRIORITY = "23_original_saturday_date_official_evidence_priority_PRIVATE.csv"
HORIZONS = (1, 3, 5)
GAPS = (0, 10)
EXPECTED_ORIGINAL_MATCHED = 538
EXPECTED_SATURDAY_EXPOSED_MATCHED = 16
EXPECTED_CONTROL_SATURDAY_ONLY = 1
FIELDS = (
    "group", "original_signal_cluster_gap_in_code_rows", "horizon_source_rows",
    "original_signal_count_after_cluster_gate", "original_group_calendar_sensitive_signal_count",
    "source_QA_matched_pairs_original", "matched_event_T_calendar_sensitive_n",
    "matched_control_T_on_23_source_saturdays_n",
    "matched_unsafe_union_n", "matched_after_excluding_unverified_saturday_exposure_n",
    "gross_event_mean_pct", "gross_control_mean_pct", "event_minus_control_mean_pp",
    "event_minus_control_median_pp", "event_minus_control_trimmed_10pct_mean_pp",
    "event_minus_control_positive_pairs_n", "event_minus_control_positive_pairs_pct",
    "leave_one_historic_symbol_out_min_pp",
    "leave_one_historic_symbol_out_max_pp", "number_of_distinct_historic_symbols",
    "no_market_calendar_issuer_pit_actions_or_fills_admitted",
    "too_few_matched_pairs_for_pattern_inference",
)


def collect_risk(sat_zip: bytes, pattern_zip: bytes) -> tuple[dict, set, set]:
    # Pair archive is checked against original provider-based SHA source proof;
    # Saturday archive separately verifies immutable original dates and flags.
    original, events, pairs = verified_paired_archive(pattern_zip)
    (impact, priority), s_manifest = open_pinned(
        sat_zip, SATURDAY_ZIP_SHA,
        (SATURDAY_EVENTS, SATURDAY_PRIORITY),
        ("event_csv_sha256", "ranked_date_csv_sha256"),
    )
    impacts, priority_rows = decode_csv(impact), decode_csv(priority)
    event_keys = {(e["stock_id"], e["event_day"]) for e in events}
    impact_keys = {(r["stock_id"], r["original_frozen_event_T"]) for r in impacts}
    if (len(events) != ORIGINAL_EVENTS or len(pairs) != EXPECTED_PAIR_ROWS
        or len(impacts) != ORIGINAL_EVENTS or event_keys != impact_keys
        or len(impact_keys) != ORIGINAL_EVENTS or len(priority_rows) != 23
        or s_manifest.get("count_summary", {}).get("total_distinct_original_events_with_shift_or_weekend_anchor") != EXPECTED_SENSITIVE_EVENTS
        or original.get("summary", {}).get("groups", {}).get("gap0|ALL_EVENTS", {}).get("matched_pairs") != EXPECTED_ORIGINAL_MATCHED):
        raise ValueError("Frozen 2232 source event, 3371 pairs, 23 Saturday or source metadata drift")
    exposed = set()
    for r in impacts:
        if (truth(r["historical_venue_session_officially_verified"])
            or truth(r["issuer_PIT_legality_and_order_fills_verified"])
            or not truth(r["no_source_prices_or_PnL_computed"])):
            raise ValueError("Nonadmitted source venue or real fill silently promoted")
        anchor = truth(r["T_on_original_source_observed_non_XTAI_saturday"])
        shift = truth(r["any_candidate_horizon_date_changes"])
        if anchor and shift:
            raise ValueError("Double-counted calendar risk")
        if anchor or shift:
            exposed.add((r["stock_id"], r["original_frozen_event_T"]))
    if len(exposed) != EXPECTED_SENSITIVE_EVENTS:
        raise ValueError("Frozen 72 source calendar-sensitive events changed")
    saturdays = set()
    for r in priority_rows:
        day = r["source_observed_saturday"]
        if (day in saturdays or
            truth(r["TWSE_historical_venue_open_primary_certification_admitted"]) or
            truth(r["TPEX_historical_venue_open_primary_certification_admitted"]) or
            truth(r["PIT_issuer_execution_certified"])):
            raise ValueError("Disputed source Saturday unexpectedly certified or repeated")
        saturdays.add(day)
    if len(saturdays) != 23:
        raise ValueError("Expected exactly 23 disputed Saturday dates")
    return {"original": original, "events": events, "pairs": pairs}, exposed, saturdays


def metrics(rows: list[dict], h: int) -> dict:
    """Published aggregate only; no per-date event or individual prices."""
    valid = []
    for r in rows:
        try:
            e = float(r[f"event_tplus{h}_gross"])
            c = float(r[f"control_tplus{h}_gross"])
            delta = float(r[f"difference_tplus{h}_percentage_points"])
        except (KeyError, TypeError, ValueError) as ex:
            raise ValueError("Missing previously SHA-pinned matched gross source outcome") from ex
        if not (abs(delta - 100 * (e-c)) < 1e-6):
            raise ValueError("Original frozen paired outcome difference inconsistent")
        valid.append((e,c,delta))
    diffs = [d for _,_,d in valid]
    codes = {r["stock_id"] for r in rows}
    loo = loo_range(rows, h, "ticker")
    return {
        "gross_event_mean_pct": round(100*statistics.mean(e for e,_,_ in valid),6) if valid else None,
        "gross_control_mean_pct": round(100*statistics.mean(c for _,c,_ in valid),6) if valid else None,
        "event_minus_control_mean_pp": round(statistics.mean(diffs),6) if valid else None,
        "event_minus_control_median_pp": round(statistics.median(diffs),6) if valid else None,
        "event_minus_control_trimmed_10pct_mean_pp": trimmed_10pct(diffs),
        "event_minus_control_positive_pairs_n": sum(x>0 for x in diffs),
        "event_minus_control_positive_pairs_pct": round(100*sum(x>0 for x in diffs)/len(diffs),6) if valid else None,
        "leave_one_historic_symbol_out_min_pp": loo["min_difference_pp"] if loo else None,
        "leave_one_historic_symbol_out_max_pp": loo["max_difference_pp"] if loo else None,
        "number_of_distinct_historic_symbols": len(codes),
    }


def summarize(original_pack: dict, exposed: set, saturdays: set) -> list[dict]:
    events, pairs, manifest = (original_pack[x] for x in ("events","pairs","original"))
    output = []
    for gap in GAPS:
        included = cluster_keep(events, gap)
        for group in GROUPS:
            population = {
                (e["stock_id"],e["event_day"])
                for e in events
                if (e["stock_id"],e["event_day"]) in included
                and (group=="ALL_EVENTS" or e[group]=="True")
            }
            source_group = manifest["summary"]["groups"][f"gap{gap}|{group}"]
            matches = [
                r for r in pairs
                if r["group"]==group and r["match_status"]=="MATCHED"
                and (r["stock_id"],r["event_day"]) in included
            ]
            if (len(population) != source_group["original_signals_count"]
                or len(matches) != source_group["matched_pairs"]):
                raise ValueError("Existing manifest group population/matched pair count changed")
            ev_unsafe = [r for r in matches if (r["stock_id"],r["event_day"]) in exposed]
            control_unsafe = [r for r in matches if r["control_day"] in saturdays]
            safe = [
                r for r in matches
                if (r["stock_id"],r["event_day"]) not in exposed
                and r["control_day"] not in saturdays
            ]
            unsafe_n = len(matches)-len(safe)
            for h in HORIZONS:
                source_stats = source_group[f"tplus{h}"]
                all_stats = metrics(matches, h)
                if (source_stats["paired_n"] != len(matches)
                    or ((source_stats["difference_event_minus_control_pp"] is None)
                         != (all_stats["event_minus_control_mean_pp"] is None))
                    or (source_stats["difference_event_minus_control_pp"] is not None and
                        abs(source_stats["difference_event_minus_control_pp"]
                            -all_stats["event_minus_control_mean_pp"]) > 0.000002)):
                    raise ValueError("Frozen source manifest published paired return differs")
                output.append({
                    "group":group,
                    "original_signal_cluster_gap_in_code_rows":gap,
                    "horizon_source_rows":h,
                    "original_signal_count_after_cluster_gate":len(population),
                    "original_group_calendar_sensitive_signal_count":len(population & exposed),
                    "source_QA_matched_pairs_original":len(matches),
                    "matched_event_T_calendar_sensitive_n":len(ev_unsafe),
                    "matched_control_T_on_23_source_saturdays_n":len(control_unsafe),
                    "matched_unsafe_union_n":unsafe_n,
                    "matched_after_excluding_unverified_saturday_exposure_n":len(safe),
                    **metrics(safe,h),
                    "no_market_calendar_issuer_pit_actions_or_fills_admitted":True,
                    "too_few_matched_pairs_for_pattern_inference":len(safe)<20,
                })
    if len(output) != len(GROUPS)*len(GAPS)*len(HORIZONS):
        raise ValueError("Incorrect eight groups/two cluster gates/three source horizons")
    overall = { (r["original_signal_cluster_gap_in_code_rows"],r["horizon_source_rows"]):r
                for r in output if r["group"]=="ALL_EVENTS" }
    if (overall[(0,1)]["source_QA_matched_pairs_original"] != EXPECTED_ORIGINAL_MATCHED
        or overall[(0,1)]["matched_event_T_calendar_sensitive_n"] != EXPECTED_SATURDAY_EXPOSED_MATCHED
        or overall[(0,1)]["matched_control_T_on_23_source_saturdays_n"] != EXPECTED_CONTROL_SATURDAY_ONLY
        or overall[(0,1)]["matched_after_excluding_unverified_saturday_exposure_n"] != 521
        or overall[(10,1)]["matched_after_excluding_unverified_saturday_exposure_n"] != 279):
        raise ValueError("Original source-only Saturday/paired-risk denominator drift")
    return output


def csv_encode(rows: list[dict]) -> bytes:
    f = io.StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    for row in rows:
        if set(row)!=set(FIELDS):
            raise ValueError("Unexpected result column or individual source data exposure")
        w.writerow({col:"" if row[col] is None else row[col] for col in FIELDS})
    return f.getvalue().encode("utf-8")


def result(sat_zip: bytes, pattern_zip: bytes) -> dict[str,bytes]:
    original_pack, exposed, saturdays = collect_risk(sat_zip,pattern_zip)
    rows = summarize(original_pack,exposed,saturdays)
    csv_out = csv_encode(rows)
    manifest = {
        "schema":STATE,
        "original_frozen_paired_zip_sha256":PATTERN_ZIP_SHA,
        "original_frozen_saturday_zip_sha256":SATURDAY_ZIP_SHA,
        "original_paired_artifact_id":PATTERN_ARTIFACT_ID,
        "original_saturday_artifact_id":SATURDAY_ARTIFACT_ID,
        "original_events":ORIGINAL_EVENTS,
        "original_pair_ledger_rows":EXPECTED_PAIR_ROWS,
        "saturday_sensitive_frozen_event_Ts":EXPECTED_SENSITIVE_EVENTS,
        "saturday_candidate_dates":len(saturdays),
        "original_matched_pairs":EXPECTED_ORIGINAL_MATCHED,
        "original_event_T_calendar_risk_matched_pairs":EXPECTED_SATURDAY_EXPOSED_MATCHED,
        "previously_unreported_control_T_on_disputed_saturday_matched_pairs":EXPECTED_CONTROL_SATURDAY_ONLY,
        "after_both_legs_calendar_exposure_excluded_matched_pairs":521,
        "after_both_legs_exclusion_and_gap10_matched_pairs":279,
        "groups":list(GROUPS),
        "pattern_cohorts_overlap":True,
        "horizons_source_rows_only":list(HORIZONS),
        "gaps_in_stock_source_rows":[0,10],
        "returns":"Tplus1_observed_open_to_TplusH_observed_close_UNADJUSTED_GROSS_NOT_A_FILL",
        "user_actual_strategy_net_profit_or_causal_edge_demonstrated":False,
        "historical_ordinary_issuer_PIT_and_market_venues_verified":False,
        "corporate_actions_dividends_and_actual_order_execution_verified":False,
        "no_new_Fugle_FinMind_TWSE_TPEx_requests":True,
        "no_private_raw_prices_event_dates_or_individual_returns_republished":True,
        "saturday_exclusion_is_EX_POST_source_quality_sensitivity_not_a_trade_filter":True,
        "derived_rows":len(rows),
        "derived_aggregate_csv_sha256":sha(csv_out),
        "derived_aggregate_csv_bytes":len(csv_out),
    }
    return {
        "historic16_saturday_masked_matched_gross_AGGREGATES.csv":csv_out,
        "manifest.json":canonical(manifest),
        "quality_gate.json":canonical({
            "status":"STOP_REVIEW_REQUIRED",
            "original_paired_ledger_and_saturday_risk_source_sha_replayed":True,
            "gross_source_outcomes_not_actual_after_cost_executable_trading":True,
            "out_of_sample_all_market_and_causal_pattern_efficiency_not_verified":True,
            "no_additional_market_HTTP":True,
        }),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--saturday-zip",required=True,type=Path)
    p.add_argument("--pattern-zip",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    outputs=result(a.saturday_zip.read_bytes(),a.pattern_zip.read_bytes())
    if a.verify:
        for name,blob in outputs.items():
            dst=a.out/name
            if dst.is_symlink() or not dst.is_file() or dst.read_bytes()!=blob:
                raise ValueError("Independent private archive source gross risk replay differs: "+name)
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for name,blob in outputs.items():
            (a.out/name).write_bytes(blob)
    rec=decode_csv(outputs["historic16_saturday_masked_matched_gross_AGGREGATES.csv"])
    overall=[r for r in rec if r["group"]=="ALL_EVENTS"]
    print(json.dumps({
        "state":STATE,
        "status":"STOP_REVIEW_REQUIRED",
        "original_frozen_volume_events":ORIGINAL_EVENTS,
        "original_matched_pairs":EXPECTED_ORIGINAL_MATCHED,
        "calendar_source_affected_pair_event_Ts":EXPECTED_SATURDAY_EXPOSED_MATCHED,
        "additional_control_on_unverified_saturday":EXPECTED_CONTROL_SATURDAY_ONLY,
        "safe_pair_n":521,
        "safe_gap10_pair_n":279,
        "source_gross_event_minus_control_pp":{
            "gap"+r["original_signal_cluster_gap_in_code_rows"]+"_Tplus"+r["horizon_source_rows"]:
                 r["event_minus_control_mean_pp"] for r in overall
        },
        "real_executable_strategy_after_cost_PnL":False,
        "verification":a.verify
    },ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
