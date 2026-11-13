"""A real first-year source QA + complete RED-2x event inventory, not PnL.

The owner changed research staging: 1y -> 3y -> 5y then 10/15/20y.
This first MVP replays existing PRIVATELY archived permitted FinMind Free
NONCOMMERCIAL 2020-2026 daily source for 3 known selected surviving stocks.
It does not claim 1y full-market research eligibility or an R-swing result.

Exact immutable GitHub original source ZIP from run 43159467288:
- 3 raw OHLCV CSVs
- every RED K + 2x T-close event since 2023 (192), including LOSERS
- source QA and original manifest
We never issue provider HTTP, discard signals on future outcomes, estimate
conditional 3-day profits, or join the 2026 latest OGD as historical PIT.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile

from research_backtest import real_three_stock_event_study as verified

SCHEMA="TW_VOLUME_V12_YEAR1_VERIFIED_REAL_3_STOCK_SOURCE_ELIGIBILITY_V1"
START="2025-11-13"
REQUESTED_END="2026-11-13"
SOURCE_MAX="2026-11-06"
EXPECTED_SOURCE_BAR_COUNT=237
EXPECTED_EVENT_TOTAL=38
EXPECTED_EVENTS={"2330":7,"2317":12,"2603":19}
SRC_ORIGINAL_ZIP_SHA=verified.GITHUB_ZIP_SHA
SOURCE_ARCHIVE_ARTIFACT_ID=13917481699
OUTPUT_EVENTS="one_year_red2x_source_event_inventory.csv"
OUTPUT_COVERAGE="one_year_source_coverage_by_issuer.csv"
PATTERNS=verified.PATTERNS
EVENT_FIELDS=(
    "signal_date","source_stock_id","last_pre_signal_bar",
    "t_close_red_2x_any_prior_vol_rule","source_volume_multiplier_rules",
    "original_event_action_risk_not_full_corporate_clearance",
    "500_pre_event_valid_bars_available",
    "observed_forward_valid_bars_until_original_source_end",
    "ten_session_followup_available_not_dynamic_exit",
    *PATTERNS,
    "source_original_event_inventory_sha256",
    "one_year_full_market_PIT_membership_verified",
    "after_cost_variable_duration_net_R_verified",
)
COVERAGE_FIELDS=(
    "stock_id","venue_source_status","requested_first_date",
    "requested_last_date","source_last_date","valid_observed_OHLCV_days_in_requested_year",
    "distinct_valid_volume_signal_events","historical_prior_500_bars_on_event_dates",
    "first_year_observed_date","last_year_observed_date",
    "source_file_raw_sha256","source_original_contract",
    "ordinary_share_and_delisted_universe_PIT_verified",
    "independent_official_session_calendar_verified",
    "cash_stock_rights_entitlement_ledger_complete",
)


def canonical(value):
    return (json.dumps(value,sort_keys=True,ensure_ascii=False,
                       separators=(",",":"))+"\n").encode("utf-8")


def csv_bytes(rows,fields):
    stream=io.StringIO(newline="")
    w=csv.DictWriter(stream,fieldnames=fields,lineterminator="\n")
    w.writeheader()
    for row in rows:
        if set(row)!=set(fields):
            raise ValueError("Unexpected one-year field, source data may be tampered")
        w.writerow(row)
    return stream.getvalue().encode("utf-8")


def opened_verified_source_zip(zipfile_bytes):
    if verified.digest(zipfile_bytes)!=SRC_ORIGINAL_ZIP_SHA:
        raise ValueError("FinMind Free original private source ZIP SHA mismatch")
    with zipfile.ZipFile(io.BytesIO(zipfile_bytes)) as z:
        if z.testzip() is not None:
            raise ValueError("Private real source ZIP member CRC mismatch")
        if set(z.namelist())!=set(verified.PINNED):
            raise ValueError("Original private source archive file inventory mismatched")
        return {
            name:z.read(name) for name in verified.PINNED
        }


def stock_coverage(source_parts,events):
    seen_by_id=Counter(e["stock_id"] for e in events)
    coverage=[]
    source_day={}

    for stock in verified.TICKERS:
        rows=list(csv.DictReader(io.StringIO(
            source_parts[f"raw/{stock}.csv"].decode("utf-8"))))
        if rows and tuple(rows[0])!=(
            "date","stock_id","open","high","low","close","volume_shares","turnover_twd"):
            raise ValueError("Raw historical OHLCV source columns changed")
        eligible=[r for r in rows if START<=r["date"]<=REQUESTED_END]
        if (len(eligible)!=EXPECTED_SOURCE_BAR_COUNT or
            not eligible or
            eligible[0]["date"]!=START or
            eligible[-1]["date"]!=SOURCE_MAX):
            raise ValueError("Original three-stock source 1y valid source-day coverage changed")
        if len({r["date"] for r in eligible})!=len(eligible):
            raise ValueError("Duplicate source-stock-day in first-year sample")
        source_day[stock]={r["date"]:idx for idx,r in enumerate(rows)}
        if any(int(source_day[stock][e["date"]])<500
               for e in events if e["stock_id"]==stock):
            raise ValueError("Some first-year red2x events lack V1.2 500 valid source bars")
        coverage.append({
            "stock_id":stock,
            "venue_source_status":"PRESENT_CURRENT_TWSE_STOCK_NOT_PIT_ISSUER_MASTER",
            "requested_first_date":START,
            "requested_last_date":REQUESTED_END,
            "source_last_date":SOURCE_MAX,
            "valid_observed_OHLCV_days_in_requested_year":len(eligible),
            "distinct_valid_volume_signal_events":seen_by_id[stock],
            "historical_prior_500_bars_on_event_dates":True,
            "first_year_observed_date":eligible[0]["date"],
            "last_year_observed_date":eligible[-1]["date"],
            "source_file_raw_sha256":verified.PINNED[f"raw/{stock}.csv"],
            "source_original_contract":"FinMind_Free_Private_NonCommercial_Only",
            "ordinary_share_and_delisted_universe_PIT_verified":False,
            "independent_official_session_calendar_verified":False,
            "cash_stock_rights_entitlement_ledger_complete":False,
        })
    return coverage,source_day


def source_outputs(zipfile_bytes):
    original=opened_verified_source_zip(zipfile_bytes)
    # This re-runs all 192 archived historic source price/event-content SHA
    # and T-1 feature checks before selecting a recent sample, thus no
    # outcome-dependent screening of successful forward returns.
    with TemporaryDirectory() as td:
        root=Path(td)
        for name,raw in original.items():
            path=root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(raw)
        all_event_labels,src_manifest=verified.read_evidence(root)
    if src_manifest["event_count"]!=192:
        raise ValueError("Frozen real source total event denominator changed")
    y=[e for e in all_event_labels if START<=e["date"]<=REQUESTED_END]
    y.sort(key=lambda e:(e["date"],e["stock_id"]))
    by_stock=dict(sorted(Counter(x["stock_id"] for x in y).items()))
    # These are fingerprint checks of the SHA-FROZEN original sample, NOT a
    # minimum number of events or required sample-size selection condition.
    if len(y)!=EXPECTED_EVENT_TOTAL or by_stock!=EXPECTED_EVENTS:
        raise ValueError("Real one-year source slice/event count mismatches pinned archive")
    coverage,days=stock_coverage(original,y)

    rows=[]
    source_volume_dates=Counter()
    right_censored=0
    for e in y:
        date_t=e["date"]
        stock=e["stock_id"]
        available=len(days[stock])-days[stock][date_t]-1
        if available<10:right_censored+=1
        source_volume_dates[date_t]+=1
        rows.append({
            "signal_date":date_t,
            "source_stock_id":stock,
            "last_pre_signal_bar":e["features_asof"],
            "t_close_red_2x_any_prior_vol_rule":True,
            "source_volume_multiplier_rules":e["event_t_volume_class"],
            "original_event_action_risk_not_full_corporate_clearance":
                e["archived_event_action_risk"],
            "500_pre_event_valid_bars_available":True,
            "observed_forward_valid_bars_until_original_source_end":available,
            "ten_session_followup_available_not_dynamic_exit":available>=10,
            **{name:bool(e[name]) for name in PATTERNS},
            "source_original_event_inventory_sha256":verified.PINNED["events.csv"],
            "one_year_full_market_PIT_membership_verified":False,
            "after_cost_variable_duration_net_R_verified":False,
        })

    evidence={
        "schema":SCHEMA,
        "research_mandate":"ONE_YEAR_FIRST_THEN_THREE_FIVE_TEN_FIFTEEN_TWENTY",
        "requested_year_first":START,
        "requested_year_last":REQUESTED_END,
        "archived_real_source_last":SOURCE_MAX,
        "source_year_until_today_complete":False,
        "provenance":"FinMind Free NONCOMMERCIAL, THREE nonrandom handpicked currently surviving TWSE codes",
        "original_private_source_GitHub_run":verified.RUN_ID,
        "original_private_source_GitHub_artifact_id":SOURCE_ARCHIVE_ARTIFACT_ID,
        "original_private_source_ZIP_SHA256":SRC_ORIGINAL_ZIP_SHA,
        "original_individual_files_SHA256":verified.PINNED,
        "observed_first_year_valid_bar_issuer_days":sum(
            c["valid_observed_OHLCV_days_in_requested_year"] for c in coverage),
        "observed_first_year_source_red2x_event_count":len(rows),
        "distinct_stocks_in_real_event_cohort":len(by_stock),
        "event_counts_by_stock":by_stock,
        "event_counts_by_month":dict(sorted(Counter(x["date"][:7] for x in y).items())),
        "distinct_trading_days_with_observed_signals":len(source_volume_dates),
        "max_different_stocks_signaling_same_day":max(source_volume_dates.values()),
        "first_year_red2x_source_frequency_per_observed_stock_day":round(
            len(rows)/sum(cov["valid_observed_OHLCV_days_in_requested_year"]
                          for cov in coverage),6),
        "T_minus1_pattern_nonexclusive_counts":{
            kind:sum(bool(e[kind]) for e in y) for kind in PATTERNS
        },
        "T_minus1_patterns_are_not_ranked_by_future_profit":True,
        "events_with_less_than_10_observed_followup_sessions":right_censored,
        "events_with_complete_500_past_valid_source_bars":len(rows),
        "signaling_rules":"red T original close>open and volume(T)>=2x ANY prior T-1/5MA/60MA",
        "pre_event_patterns_source_asof":"PRE-T only, seven nonexclusive labels; no outcome selection",
        "sample_size_threshold_for_new_staging":None,
        "no_outcome_winner_filter_applied":True,
        "readiness":"REAL_SOURCE_OBSERVATION_ONLY_NOT_MARKETWIDE_OR_PNL",
        "no_new_market_provider_requests":True,
        "known_missing":"2026-11-09 onward not included; archived 2317 2025-07-30 source invalid zero row before study period; contemporary corporate-action event list not comprehensive",
        "historic_PIT_ordinary_delisted_TWSE_TPEX_membership":"NOT_VERIFIED",
        "marketwide_issuer_day_coverage_denominator":"UNKNOWN",
        "full_market_2025_11_to_2026_11_eligible_trading_day_coverage":"NOT_VERIFIED",
        "issuer_corporate_ex_record_payment_reduction_merger_entitlements":"NOT_VERIFIED",
        "official_venue_sessions_and_halts":"NOT_VERIFIED",
        "actual_transaction_entry_exit_fills":"NOT_VERIFIED",
        "dynamic_V12_variable_holding_realized_net_R":"NOT_COMPUTED",
    }

    ev=csv_bytes(rows,EVENT_FIELDS)
    cov=csv_bytes(coverage,COVERAGE_FIELDS)
    evidence.update({
        "events_csv_SHA256":verified.digest(ev),
        "events_csv_bytes":len(ev),
        "coverage_csv_SHA256":verified.digest(cov),
        "coverage_csv_bytes":len(cov),
    })
    qa={
        "status":"STOP_REVIEW_REQUIRED",
        "pilot_source_three_stock_year_event_inventory_reproduced":True,
        "eligible_to_compute_source_red2x_frequency_descriptive":True,
        "eligible_to_assert_one_year_all_market_volume_pattern_effect":False,
        "eligible_to_assert_any_realized_after_cost_R_swing_PnL":False,
        "no_minimum_500_event_count_gate":True,
        "all_signals_include_winners_losers_flat_and_censored_if_unobserved":True,
        "source_valid_current_sample_not_unbiased_survival_free_stock_universe":True,
        "missing_source_days_after_2026_11_06":"NOT_ACQUIRED",
        "ordinary_stock_PIT_and_delisted_universe":"NOT_VERIFIED",
        "historic_ex_date_record_payment_and_issuer_rights":"NOT_VERIFIED",
        "official_all_venue_trading_day_reconciliation":"NOT_VERIFIED",
    }
    return {
        OUTPUT_EVENTS:ev,
        OUTPUT_COVERAGE:cov,
        "manifest.json":canonical(evidence),
        "quality_gate.json":canonical(qa),
    }


def run(archive:Path, out:Path,*, verify=False):
    files=source_outputs(archive.read_bytes())
    if verify:
        if not out.is_dir() or out.is_symlink():
            raise ValueError("Missing first-year research output")
        if {p.name for p in out.iterdir()}!=set(files):
            raise ValueError("First year derived source inventory changed")
        for name,blob in files.items():
            path=out/name
            if path.is_symlink() or not path.is_file() or path.read_bytes()!=blob:
                raise ValueError("First year original event cohort byte replay mismatch: "+name)
    else:
        out.mkdir(parents=True,exist_ok=False)
        for name,blob in files.items():
            (out/name).write_bytes(blob)
    manifest=json.loads(files["manifest.json"])
    return {
        "one_year_observed_issuer_daily_bars":manifest["observed_first_year_valid_bar_issuer_days"],
        "one_year_verified_source_volume_event_candidates":manifest["observed_first_year_source_red2x_event_count"],
        "issuer_count":manifest["distinct_stocks_in_real_event_cohort"],
        "original_data_through":manifest["archived_real_source_last"],
        "one_year_full_market_research_verified":False,
        "after_cost_dynamic_R_pnl_verified":False,
        "source_original_zip_sha_replay":True,
        "independent_derived_byte_replay":verify,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    print(json.dumps(run(args.original_zip,args.out,verify=args.verify),
                     ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
