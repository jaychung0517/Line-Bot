"""Offline original 1,900-volume-signal issuer/era-weighting robustness.

The original PRIVATE FinMind Free NONCOMMERCIAL 16-episode event ledger and
23 disputed Saturday source audit are SHA-pinned and independently replayed.
We never fetch new market data, tune a trading signal, or imply legal all-stock
PIT coverage, adjusted total return, actual fills or positive net trading PnL.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from research_backtest.historic_sixteen_outlier_robustness import (
    archive as original_archive, ZIP_SHA as ORIGINAL_ZIP_SHA,
)
from research_backtest.historic16_pattern_saturday_source_risk import (
    SATURDAY_ZIP_SHA, SATURDAY_EVENTS, open_pinned, decode_csv, truth,
    canonical, sha,
)
from research_backtest.historic_exit_sixteen_tminus1_controls import (
    GROUPS, cluster_keep,
)

SCHEMA = "FROZEN_16_SOURCE_EQUAL_ISSUER_ISSUER_YEAR_ERA_ROBUSTNESS_V1"
PERIODS = (
    "ALL_OBSERVED_SOURCE_2006_2023",
    "PRE_2017_05_15",
    "FROM_2017_05_15",
    "ERA_2017_2019",
    "ERA_2020_2023",
)
CALENDAR_MASKS = ("ORIGINAL_SOURCE_ONLY", "EXCLUDE_72_UNVERIFIED_SATURDAY_RISK")
GAPS = (0, 10)
HORIZONS = (1, 3, 5)
MIN_EVENTS_REPORT = 20
MIN_ISSUERS_REPORT = 3
FIELDS = (
    "source_period", "calendar_sensitivity", "frozen_signal_gap_source_rows",
    "frozen_Tminus1_pattern_group", "future_horizon_source_rows",
    "eligible_original_event_n", "historical_issuer_code_n",
    "historical_issuer_code_year_cluster_n", "largest_code_share_of_events_pct",
    "event_weighted_mean_gross_pct", "event_weighted_median_gross_pct",
    "event_weighted_trimmed10_gross_pct",
    "equal_code_mean_of_code_means_gross_pct",
    "equal_code_year_mean_of_code_year_means_gross_pct",
    "issuer_codes_with_positive_mean_n", "event_weighted_positive_gross_pct",
    "leave_one_issuer_code_out_event_weighted_min_pct",
    "leave_one_issuer_code_out_event_weighted_max_pct",
    "leave_one_issuer_code_out_equal_code_min_pct",
    "leave_one_issuer_code_out_equal_code_max_pct",
    "outcome_suppressed_small_events_or_issuer_codes",
    "price_is_unadjusted_unfilled_source_only",
)


def source_inputs(sat_zip: bytes, pair_zip: bytes) -> tuple[list[dict], set]:
    original, events, pairs = original_archive(pair_zip)  # exact SHA, inner manifest
    (impacted,), source_manifest = open_pinned(
        sat_zip, SATURDAY_ZIP_SHA, (SATURDAY_EVENTS,), ("event_csv_sha256",)
    )
    impacts = decode_csv(impacted)
    event_keys = {(r["stock_id"], r["event_day"]) for r in events}
    risk_keys = {(r["stock_id"], r["original_frozen_event_T"]) for r in impacts}
    if (len(events) != 2232 or len(impacts) != 2232
        or len(event_keys) != 2232 or event_keys != risk_keys
        or len(pairs) != 3371
        or original.get("summary", {}).get("source_strict_qa_events") != 1900
        or source_manifest.get("count_summary", {}).get(
            "total_distinct_original_events_with_shift_or_weekend_anchor") != 72):
        raise ValueError("Prior original 2232 events / 1900 source QA / 23 Saturday ledger drift")
    risk = set()
    for r in impacts:
        if (truth(r["historical_venue_session_officially_verified"])
            or truth(r["issuer_PIT_legality_and_order_fills_verified"])
            or not truth(r["no_source_prices_or_PnL_computed"])):
            raise ValueError("Original source-only disputed Saturday cannot be certified")
        anchor = truth(r["T_on_original_source_observed_non_XTAI_saturday"])
        shifted = truth(r["any_candidate_horizon_date_changes"])
        if anchor and shifted:
            raise ValueError("Risk anchor double counted")
        if anchor or shifted:
            risk.add((r["stock_id"], r["event_day"] if "event_day" in r else
                      r["original_frozen_event_T"]))
    if len(risk) != 72:
        raise ValueError("Original Saturday-sensitive 72 source signals drift")
    strict = [r for r in events if r["strict_forward_source_qa_pass"] == "True"]
    if (len(strict) != 1900
        or len({r["stock_id"] for r in strict}) != 15
        or sum(r["event_day"] >= "2017-05-15" for r in strict) != 578
        or len({r["stock_id"] for r in strict if r["event_day"] >= "2017-05-15"}) != 7):
        raise ValueError("Original 1900/578/15/7 historical coverage diverged")
    for r in strict:
        if r["source_qa_pass"] != "True" or r["forward10_observed"] != "True":
            raise ValueError("Missing original source-only forward QA")
        if any(r.get(g) not in ("True", "False") for g in GROUPS[1:]):
            raise ValueError("Original T-minus-one seven-pattern labels invalid")
        for h in HORIZONS:
            if not r.get(f"event_tplus{h}_gross"):
                raise ValueError("Original strict source horizon gross price unavailable")
    return events, risk


def in_period(r: dict, period: str) -> bool:
    d = r["event_day"]
    if period == PERIODS[0]:
        return True
    if period == PERIODS[1]:
        return d < "2017-05-15"
    if period == PERIODS[2]:
        return d >= "2017-05-15"
    if period == PERIODS[3]:
        return "2017-05-15" <= d < "2020-01-01"
    if period == PERIODS[4]:
        return "2020-01-01" <= d <= "2023-12-31"
    raise ValueError("Unknown preregistered market-source period")


def round6(x):
    return round(x, 6)


def gross_metrics(rows: list[dict], horizon: int) -> dict:
    buckets = defaultdict(list)
    by_code_year = defaultdict(list)
    values = []
    for r in rows:
        try:
            v = 100.0 * float(r[f"event_tplus{horizon}_gross"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Original source event future gross invalid") from exc
        if not math.isfinite(v) or v <= -100 or v > 100000:
            raise ValueError("Nonfinite or impossible original source return")
        values.append(v)
        buckets[r["stock_id"]].append(v)
        by_code_year[(r["stock_id"], r["event_day"][:4])].append(v)
    n, codes = len(values), len(buckets)
    concentration = (
        round6(100 * max(len(v) for v in buckets.values()) / n) if n else None
    )
    core = {
        "eligible_original_event_n": n,
        "historical_issuer_code_n": codes,
        "historical_issuer_code_year_cluster_n": len(by_code_year),
        "largest_code_share_of_events_pct": concentration if n >= MIN_EVENTS_REPORT else None,
    }
    metric_names = (
        "event_weighted_mean_gross_pct",
        "event_weighted_median_gross_pct",
        "event_weighted_trimmed10_gross_pct",
        "equal_code_mean_of_code_means_gross_pct",
        "equal_code_year_mean_of_code_year_means_gross_pct",
        "issuer_codes_with_positive_mean_n",
        "event_weighted_positive_gross_pct",
        "leave_one_issuer_code_out_event_weighted_min_pct",
        "leave_one_issuer_code_out_event_weighted_max_pct",
        "leave_one_issuer_code_out_equal_code_min_pct",
        "leave_one_issuer_code_out_equal_code_max_pct",
    )
    if n < MIN_EVENTS_REPORT or codes < MIN_ISSUERS_REPORT:
        core.update({k: None for k in metric_names})
        core["outcome_suppressed_small_events_or_issuer_codes"] = True
        return core
    means_by_code = {k: statistics.mean(v) for k, v in buckets.items()}
    cut = int(n * .1)
    trimmed = sorted(values)
    trimmed = trimmed[cut:n-cut]
    loo_event = []
    loo_issuer = []
    for code in sorted(buckets):
        remainder_values = [v for r,v in zip(rows, values) if r["stock_id"] != code]
        remainder_issuers = [mean for k, mean in means_by_code.items() if k != code]
        if not remainder_values or not remainder_issuers:
            raise ValueError("Leave-one issuer source sample unexpectedly empty")
        loo_event.append(statistics.mean(remainder_values))
        loo_issuer.append(statistics.mean(remainder_issuers))
    core.update({
        "event_weighted_mean_gross_pct": round6(statistics.mean(values)),
        "event_weighted_median_gross_pct": round6(statistics.median(values)),
        "event_weighted_trimmed10_gross_pct": round6(statistics.mean(trimmed)),
        "equal_code_mean_of_code_means_gross_pct": round6(statistics.mean(means_by_code.values())),
        "equal_code_year_mean_of_code_year_means_gross_pct": round6(statistics.mean(
            statistics.mean(v) for v in by_code_year.values()
        )),
        "issuer_codes_with_positive_mean_n": sum(v > 0 for v in means_by_code.values()),
        "event_weighted_positive_gross_pct": round6(
            100 * sum(x > 0 for x in values) / n
        ),
        "leave_one_issuer_code_out_event_weighted_min_pct": round6(min(loo_event)),
        "leave_one_issuer_code_out_event_weighted_max_pct": round6(max(loo_event)),
        "leave_one_issuer_code_out_equal_code_min_pct": round6(min(loo_issuer)),
        "leave_one_issuer_code_out_equal_code_max_pct": round6(max(loo_issuer)),
        "outcome_suppressed_small_events_or_issuer_codes": False,
    })
    return core


def aggregate(events: list[dict], risk: set) -> list[dict]:
    signal_keep10 = cluster_keep(events, 10)  # from ALL 2232 T before any future outcome
    strict = [r for r in events if r["strict_forward_source_qa_pass"] == "True"]
    out = []
    for period in PERIODS:
        period_rows = [r for r in strict if in_period(r, period)]
        for mask in CALENDAR_MASKS:
            eligible = [
                r for r in period_rows
                if mask == CALENDAR_MASKS[0]
                or (r["stock_id"], r["event_day"]) not in risk
            ]
            for gap in GAPS:
                kept = [
                    r for r in eligible
                    if gap == 0 or (r["stock_id"], r["event_day"]) in signal_keep10
                ]
                for group in GROUPS:
                    selections = [
                        r for r in kept
                        if group == "ALL_EVENTS" or r[group] == "True"
                    ]
                    for h in HORIZONS:
                        out.append({
                            "source_period": period,
                            "calendar_sensitivity": mask,
                            "frozen_signal_gap_source_rows": gap,
                            "frozen_Tminus1_pattern_group": group,
                            "future_horizon_source_rows": h,
                            **gross_metrics(selections, h),
                            "price_is_unadjusted_unfilled_source_only": True,
                        })
    if len(out) != len(PERIODS)*len(CALENDAR_MASKS)*len(GAPS)*len(GROUPS)*len(HORIZONS):
        raise ValueError("Research cells changed")
    indexed = {(r["source_period"],r["calendar_sensitivity"],
                r["frozen_signal_gap_source_rows"],r["frozen_Tminus1_pattern_group"],
                r["future_horizon_source_rows"]):r for r in out}
    def cell(period, mask=CALENDAR_MASKS[0], gap=0, group="ALL_EVENTS",h=5):
        return indexed[(period,mask,gap,group,h)]
    if (cell(PERIODS[0])["eligible_original_event_n"] != 1900
        or cell(PERIODS[2])["eligible_original_event_n"] != 578
        or cell(PERIODS[3])["eligible_original_event_n"] != 365
        or cell(PERIODS[4])["eligible_original_event_n"] != 213
        or cell(PERIODS[0], CALENDAR_MASKS[1])["eligible_original_event_n"] != 1838
        or cell(PERIODS[2], CALENDAR_MASKS[1])["eligible_original_event_n"] != 566
        or cell(PERIODS[0], gap=10)["eligible_original_event_n"] != 830
        or cell(PERIODS[0], group="bullish_fvg")["eligible_original_event_n"] != 315
        or cell(PERIODS[2], group="bullish_fvg")["eligible_original_event_n"] != 85):
        raise ValueError("Original source period, 72 Saturday, gap10 or FVG denominator drift")
    return out


def csv_data(rows: list[dict]) -> bytes:
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        if set(r) != set(FIELDS):
            raise ValueError("Private ticker, date or individual source price entered output")
        w.writerow({k: "" if r[k] is None else r[k] for k in FIELDS})
    return out.getvalue().encode("utf-8")


def result(sat_zip: bytes, price_ledger_zip: bytes) -> dict[str, bytes]:
    events,risk = source_inputs(sat_zip,price_ledger_zip)
    rows = aggregate(events,risk)
    data = csv_data(rows)
    manifest = {
        "schema": SCHEMA,
        "original_private_full_signal_pattern_ledger_sha256": ORIGINAL_ZIP_SHA,
        "original_private_23_Saturday_source_ledger_sha256": SATURDAY_ZIP_SHA,
        "original_red_2x_signal_T": 2232,
        "original_valid_source_forward_QA_signal_count": 1900,
        "all_valid_source_historic_issuer_code_n": 15,
        "since_2017_05_15_valid_source_signal_n": 578,
        "since_2017_05_15_unique_source_issuer_code_n": 7,
        "era_2017_2019_valid_source_signal_n": 365,
        "era_2020_2023_valid_source_signal_n": 213,
        "future_source_last_original_event_year": 2023,
        "original_source_date_saturday_risk_events": 72,
        "source_rights_bulk_licensed_and_real_issuer_PIT_verified": False,
        "all_market_TWSE_TPEX_and_adjusted_total_returns_verified": False,
        "actual_Tplus1_open_executable_after_cost_PnL_and_OOS_verified": False,
        "code_equal_or_code_year_equal_are_exploratory_not_portfolio_weight": True,
        "stock_issuer_code_does_not_prove_historic_issuer_identity_PIT": True,
        "leave_one_code_out_is_sensitivity_NOT_statistical_confidence_interval": True,
        "Tminus1_seven_patterns_are_original_overlap_and_NOT_independent": True,
        "expost_source_QA_calendar_and_future10_are_not_trading_features": True,
        "no_market_provider_HTTP_no_credentials_no_new_source_data": True,
        "no_private_source_quotes_event_dates_symbol_level_returns_republished": True,
        "outcome_cells_suppressed_when_n_lt20_or_codes_lt3": True,
        "sample_periods": list(PERIODS),
        "source_calendar_masks": list(CALENDAR_MASKS),
        "original_signal_gaps": list(GAPS),
        "horizons_original_source_rows": list(HORIZONS),
        "aggregate_cells":len(rows),
        "aggregate_csv_sha256":sha(data),
        "aggregate_csv_bytes":len(data),
    }
    return {
        "historic16_issuer_equal_era_gross_ROBUSTNESS_AGGREGATE.csv":data,
        "manifest.json":canonical(manifest),
        "quality_gate.json":canonical({
            "status":"STOP_REVIEW_REQUIRED",
            "strict_sha_pinned_original_source_replayed":True,
            "sampled_15_issuer_codes_not_all_2017_2026_market":True,
            "actual_executable_after_cost_trading_profit_NOT_VERIFIED":True,
            "no_original_prices_or_trading_API_calls":True,
        }),
    }


def main() -> None:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-zip",required=True,type=Path)
    p.add_argument("--saturday-zip",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    outputs=result(args.saturday_zip.read_bytes(),args.original_zip.read_bytes())
    if args.verify:
        for name, raw in outputs.items():
            f=args.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=raw:
                raise ValueError("Source archive derived gross issuer/era aggregate replay changed: "+name)
    else:
        args.out.mkdir(parents=True,exist_ok=False)
        for name,raw in outputs.items():
            (args.out/name).write_bytes(raw)
    rows=decode_csv(outputs["historic16_issuer_equal_era_gross_ROBUSTNESS_AGGREGATE.csv"])
    brief={
        r["source_period"]+"|"+r["frozen_Tminus1_pattern_group"]+"|T+"+r["future_horizon_source_rows"]: {
            "n":r["eligible_original_event_n"],
            "issuer_codes":r["historical_issuer_code_n"],
            "event_weighted_mean_pct":r["event_weighted_mean_gross_pct"],
            "equal_code_gross_mean_pct":r["equal_code_mean_of_code_means_gross_pct"],
            "equal_code_year_gross_mean_pct":r["equal_code_year_mean_of_code_year_means_gross_pct"],
            "trimmed_10pct_event_gross_mean_pct":r["event_weighted_trimmed10_gross_pct"],
        } for r in rows if r["calendar_sensitivity"]==CALENDAR_MASKS[0]
                     and r["frozen_signal_gap_source_rows"]=="0"
                     and r["frozen_Tminus1_pattern_group"] in ("ALL_EVENTS","bullish_fvg")
    }
    print(json.dumps({
        "quality_status":"STOP_REVIEW_REQUIRED",
        "source_original_event_Ts":2232,
        "strict_expost_source_quality_events":1900,
        "source_period_event_weight_and_stock_equal_robustness":brief,
        "real_after_cost_issuer_pit_marketwide_strategy_PnL":False,
        "independent_replay":args.verify,
    },sort_keys=True))


if __name__=="__main__":
    main()
