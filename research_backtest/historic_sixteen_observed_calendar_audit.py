"""Source-pinned 16-code observed-bars vs elapsed calendar duration QA.

Private FinMind Free NONCOMMERCIAL only, entirely offline. This is an EX-POST
observability audit, NOT exchange session PIT, tradeability or adjusted PnL.
It leaves archived T−1 patterns and every matched control unchanged.
"""
from __future__ import annotations
import argparse
import csv
import io
import json
import math
import statistics
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

from research_backtest.historic_exit_sixteen_tminus1_controls import (
    PRICE_SOURCE_ZIP_SHA256, COLUMNS, PAIR_COLUMNS, GAPS, GROUPS, HORIZONS,
    csv_encode, cluster_keep, canonical_json, digest,
    unpack_pinned_price_archive, replay as original_source_replay,
)
from research_backtest.historic_exit_sixteen_price_coverage import (
    COHORT_ARCHIVE_SHA, verified_cohort_zip,
)
from research_backtest.historic_sixteen_outlier_robustness import (
    ZIP_SHA as MATCHED_ZIP_SHA, archive as original_matched_archive,
)

STATE = "HISTORIC_16_POSTHOC_VALID_STOCK_BARS_NOT_VERIFIED_EXCHANGE_SESSIONS"
TMAX = 10
GAP_DAYS = (8, 14, 30)
ENTRY_VOLUME_SHARES = (1000, 10000, 100000, 500000)
SOURCE_6149_DOCUMENTARY_STATUS = (
    "2008-09-02 newspaper reported prior bounced-check "
    "prepayment-trading status, late quarterly filing and proposed "
    "regulator-approved stop. Not proven exact halt dates."
)
UNVERIFIED = (
    "all_market_2006_2025_twse_tpex_pit_ordinary_shares",
    "all_historical_issuer_board_identity_proven",
    "historical_exchange_open_sessions_and_stock_trading_status",
    "tplusH_is_H_actual_market_sessions",
    "next_stock_observed_bar_guaranteed_next_executable_trade_day",
    "all_actions_dividends_shareholdings_adjusted",
    "actual_limit_order_fills_fees_tax_investable_pnl",
    "provider_commercial_raw_usage_authorized",
)
EVENT_COLS = (
    "stock_id","event_day","horizon_observed_stock_bars",
    "tplus1_date","tplusH_date","calendar_days_T_to_Tplus1",
    "calendar_days_T_to_TplusH","largest_observed_bar_gap_days_T_to_TplusH",
    "gap_any_8days","gap_any_14days","gap_any_30days",
    "tplus1_volume_shares",
    "tplus1_volume_le1000","tplus1_volume_le10000",
    "tplus1_volume_le100000","tplus1_volume_lt500000",
    "missing_future_observed_stock_bars","original_source_strict_qa",
    "historical_issuer_trading_status_verified",
)
PAIRED_COLS = (
    "group","stock_id","event_day","control_day",
    "horizon_observed_stock_bars","event_calendar_days",
    "control_calendar_days","event_largest_gap",
    "control_largest_gap","either_leg_gap_ge8days",
    "either_leg_gap_ge14days","either_leg_gap_ge30days",
    "either_leg_tplus1_volume_le1000",
    "either_leg_tplus1_volume_le10000",
    "either_leg_tplus1_volume_le100000",
    "either_leg_tplus1_volume_lt500000",
    "actual_exchange_session_count_verified",
)

def caldays(a,b):
    return (date.fromisoformat(b)-date.fromisoformat(a)).days


def observation(bars,idx,h):
    """Observe actual source bar dates only; NOT official exchange sessions."""
    if idx < 0 or idx >= len(bars):
        raise ValueError("Source index invalid")
    if h not in HORIZONS:
        raise ValueError("Unregistered observed K-bar horizon")
    if idx+h >= len(bars):
        return {
            "tplus1_date":None,"tplusH_date":None,
            "calendar_days_T_to_Tplus1":None,
            "calendar_days_T_to_TplusH":None,
            "largest_observed_bar_gap_days_T_to_TplusH":None,
            **{f"gap_any_{v}days":None for v in GAP_DAYS},
            "tplus1_volume_shares":None,
            **{f"tplus1_volume_le{v}":None for v in ENTRY_VOLUME_SHARES[:-1]},
            "tplus1_volume_lt500000":None,
            "missing_future_observed_stock_bars":True,
        }
    a,b=bars[idx],bars[idx+1]
    end=bars[idx+h]
    spans=[caldays(bars[j-1]["date"],bars[j]["date"])
           for j in range(idx+1,idx+h+1)]
    if not spans or min(spans)<1:
        raise ValueError("Source chronology invalid")
    v=b["volume_shares"]
    if not isinstance(v,(float,int)) or not math.isfinite(v) or v<0:
        raise ValueError("Invalid T+1 observed volume")
    max_gap=max(spans)
    return {
        "tplus1_date":b["date"],"tplusH_date":end["date"],
        "calendar_days_T_to_Tplus1":spans[0],
        "calendar_days_T_to_TplusH":caldays(a["date"],end["date"]),
        "largest_observed_bar_gap_days_T_to_TplusH":max_gap,
        **{f"gap_any_{d}days":max_gap>=d for d in GAP_DAYS},
        "tplus1_volume_shares":v,
        "tplus1_volume_le1000":v<=1000,
        "tplus1_volume_le10000":v<=10000,
        "tplus1_volume_le100000":v<=100000,
        "tplus1_volume_lt500000":v<500000,
        "missing_future_observed_stock_bars":False,
    }


def read_bars(root):
    manifest=json.loads((root/"manifest.json").read_bytes())
    out={}
    for item in manifest["quality"]:
        code=item["stock_id"]
        if code in out:
            raise ValueError("Multiple issuer episodes under one code require episode join")
        p=item["normalized_price"]
        if not p:
            out[code]=[]
            continue
        blob=(root/p["path"]).read_bytes()
        if digest(blob)!=p["sha256"] or len(blob)!=p["bytes"]:
            raise ValueError("Original provider normalized source bytes changed")
        rows=list(csv.DictReader(io.StringIO(blob.decode("utf-8"),newline="")))
        if len(rows)!=item["valid_bars"]:
            raise ValueError("Missing source bars")
        bars=[{
            "date":x["date"],"stock_id":x["stock_id"],
            "volume_shares":float(x["volume_shares"]),
        } for x in rows]
        if any(x["stock_id"]!=code for x in bars):
            raise ValueError("Archive source contains a different stock code")
        if any(a["date"]>=b["date"] for a,b in zip(bars,bars[1:])):
            raise ValueError("Unsorted or duplicate original source dates")
        out[code]=bars
    if len(out)!=16 or sum(len(x) for x in out.values())!=26363:
        raise ValueError("Wrong original historical episode/valid source bar count")
    return out


def compute(cohort_zip,price_zip,pairs_zip):
    if (digest(cohort_zip)!=COHORT_ARCHIVE_SHA
        or digest(price_zip)!=PRICE_SOURCE_ZIP_SHA256
        or digest(pairs_zip)!=MATCHED_ZIP_SHA):
        raise ValueError("At least one original immutable source ZIP SHA is wrong")
    verified_cohort_zip(cohort_zip)
    orig_manifest,archived_events,archived_pairs=original_matched_archive(pairs_zip)
    with tempfile.TemporaryDirectory(prefix="tw-volume-session-risk-") as temporary:
        root=Path(temporary)/"raw"
        root.mkdir()
        unpack_pinned_price_archive(price_zip,root)
        manifest,events,pairs=original_source_replay(root,cohort_zip)
        if (orig_manifest["summary"]!=manifest["summary"]
            or len(events)!=2232 or len(pairs)!=3371
            or csv_encode(COLUMNS,events)!=csv_encode(COLUMNS,archived_events)
            or csv_encode(PAIR_COLUMNS,pairs)!=csv_encode(PAIR_COLUMNS,archived_pairs)):
            raise ValueError("Original 16-code signal and control source replays differ")
        bars=read_bars(root)
        event_map={(e["stock_id"],e["event_day"]):e for e in events}
        if len(event_map)!=2232:
            raise ValueError("Original source event count not unique")
        ledger=[]
        by_key={}
        for e in events:
            code=e["stock_id"]; idx=int(e["t_index"]); b=bars[code]
            if b[idx]["date"]!=e["event_day"]:
                raise ValueError("Original volume signal source day/index changed")
            for h in HORIZONS:
                o=observation(b,idx,h)
                row={
                    "stock_id":code,"event_day":e["event_day"],
                    "horizon_observed_stock_bars":h,**o,
                    "original_source_strict_qa":bool(e["strict_forward_source_qa_pass"]),
                    "historical_issuer_trading_status_verified":False,
                }
                ledger.append(row)
                by_key[(code,e["event_day"],h)]=row
        # Return only matched source pairs, but preserve original 3,371 row
        # denominator in report; no controls chosen anew or altered.
        paired=[]
        for p in pairs:
            if p["match_status"]!="MATCHED":
                continue
            code=p["stock_id"];b=bars[code]
            ix=int(p["control_t_index"])
            if b[ix]["date"]!=p["control_day"]:
                raise ValueError("Original matched control date/index changed")
            for h in HORIZONS:
                a=by_key[(code,p["event_day"],h)]
                c=observation(b,ix,h)
                if a["missing_future_observed_stock_bars"] or c["missing_future_observed_stock_bars"]:
                    raise ValueError("Strict matched source pair is right-censored")
                row={"group":p["group"],"stock_id":code,
                     "event_day":p["event_day"],"control_day":p["control_day"],
                     "horizon_observed_stock_bars":h,
                     "event_calendar_days":a["calendar_days_T_to_TplusH"],
                     "control_calendar_days":c["calendar_days_T_to_TplusH"],
                     "event_largest_gap":a["largest_observed_bar_gap_days_T_to_TplusH"],
                     "control_largest_gap":c["largest_observed_bar_gap_days_T_to_TplusH"],
                     "actual_exchange_session_count_verified":False,
                }
                for d in GAP_DAYS:
                    row[f"either_leg_gap_ge{d}days"] = bool(
                        a[f"gap_any_{d}days"] or c[f"gap_any_{d}days"])
                for v in ENTRY_VOLUME_SHARES[:-1]:
                    row[f"either_leg_tplus1_volume_le{v}"]=bool(
                        a[f"tplus1_volume_le{v}"] or c[f"tplus1_volume_le{v}"])
                row["either_leg_tplus1_volume_lt500000"]=bool(
                    a["tplus1_volume_lt500000"] or c["tplus1_volume_lt500000"])
                paired.append(row)
        pair_index={(r["group"],r["stock_id"],r["event_day"],r["horizon_observed_stock_bars"]):r
                    for r in paired}
        if len(pair_index)!=len(paired):
            raise ValueError("Duplicate paired historical source risk label")
        stock_totals={}
        for code in sorted(bars):
            stock_events=[e for e in events if e["stock_id"]==code]
            stock_pairs=[p for p in pairs if p["stock_id"]==code and p["group"]=="ALL_EVENTS"]
            matched=[p for p in stock_pairs if p["match_status"]=="MATCHED"]
            labels=[by_key[(code,e["event_day"],5)] for e in stock_events]
            b=bars[code]
            stock_totals[code]={
                "observed_source_bars":len(b),
                "first_provider_date":b[0]["date"] if b else None,
                "last_provider_date":b[-1]["date"] if b else None,
                "red_2x_events":len(stock_events),
                "source_quality_strict_events":sum(bool(x["strict_forward_source_qa_pass"]) for x in stock_events),
                "same_code_ALL_EVENTS_matched_pairs":len(matched),
                "events_Tplus5_censored":sum(x["missing_future_observed_stock_bars"] for x in labels),
                "events_Tplus5_observed_stock_gap_ge8days":sum(x["gap_any_8days"] is True for x in labels),
                "events_Tplus5_observed_stock_gap_ge14days":sum(x["gap_any_14days"] is True for x in labels),
                "events_Tplus5_Tplus1_volume_le10000":sum(x["tplus1_volume_le10000"] is True for x in labels),
                "issuer_day_legal_identity_verified":False,
            }
        b=bars["6149"]
        for a,z,days in [
            ("2006-12-29","2007-04-23",115),
            ("2007-10-31","2007-11-20",20),
            ("2008-06-20","2008-07-07",17),
            ("2008-08-15","2008-08-26",11),
        ]:
            mapping={x["date"]:i for i,x in enumerate(b)}
            if a not in mapping or z not in mapping or mapping[z]!=mapping[a]+1 or caldays(a,z)!=days:
                raise ValueError("Original 6149 exceptional gap source chronology changed")
        if stock_totals["6149"]["last_provider_date"]!="2008-09-10":
            raise ValueError("6149 source coverage endpoint changed")
        results={}
        for gap in GAPS:
            kept=cluster_keep(events,gap)
            for group in GROUPS:
                for h in HORIZONS:
                    selected=[p for p in pairs if p["group"]==group and
                              p["match_status"]=="MATCHED" and
                              (p["stock_id"],p["event_day"]) in kept]
                    n=orig_manifest["summary"]["groups"][f"gap{gap}|{group}"][f"tplus{h}"]["paired_n"]
                    if len(selected)!=n:
                        raise ValueError("Matching sample or frozen 0/5/10/20 cluster denominator changed")
                    sample=[pair_index[(p["group"],p["stock_id"],p["event_day"],h)] for p in selected]
                    results[f"gap{gap}|{group}|tplus{h}"]={
                        "original_strict_matched_pairs":len(sample),
                        "either_leg_gap_ge8days":sum(x["either_leg_gap_ge8days"] for x in sample),
                        "either_leg_gap_ge14days":sum(x["either_leg_gap_ge14days"] for x in sample),
                        "either_leg_gap_ge30days":sum(x["either_leg_gap_ge30days"] for x in sample),
                        "either_leg_tplus1_volume_le1000":sum(x["either_leg_tplus1_volume_le1000"] for x in sample),
                        "either_leg_tplus1_volume_le10000":sum(x["either_leg_tplus1_volume_le10000"] for x in sample),
                        "either_leg_tplus1_volume_le100000":sum(x["either_leg_tplus1_volume_le100000"] for x in sample),
                        "either_leg_tplus1_volume_lt500000":sum(x["either_leg_tplus1_volume_lt500000"] for x in sample),
                        "calendar_span_event_median_days":round(statistics.median(
                            x["event_calendar_days"] for x in sample),3) if sample else None,
                        "calendar_span_event_max_days":max((x["event_calendar_days"] for x in sample),default=None),
                    }
        report={
            "schema_version":1,"state":STATE,
            "cohort_archive_sha256":COHORT_ARCHIVE_SHA,
            "original_price_archive_sha256":PRICE_SOURCE_ZIP_SHA256,
            "matched_archive_sha256":MATCHED_ZIP_SHA,
            "all_archived_source_events_and_control_pairs_byte_replayed":True,
            "source_is_private_finmind_free_noncommercial":True,
            "zero_new_market_data_requests":True,
            "posthoc_observed_bar_eligibility_not_exante":True,
            "observed_stock_bar_not_verified_exchange_trading_session":True,
            "known_6149_2008_newspaper_asof":"2008-09-02",
            "known_6149_2008_newspaper_url":"https://ec.ltn.com.tw/article/paper/239696",
            "known_6149_2008_newspaper_qualifier":SOURCE_6149_DOCUMENTARY_STATUS,
            "known_6149_2007_2008_gap_cause_unverified":True,
            "original_issuer_exit_cohorts":16,
            "original_valid_ohlcv_bars":26363,
            "original_source_red_2x_events":len(events),
            "original_matched_group_status_rows":len(pairs),
            "observed_horizons":list(HORIZONS),
            "calendar_gap_review_thresholds_days":list(GAP_DAYS),
            "entry_source_volume_review_thresholds_shares":list(ENTRY_VOLUME_SHARES),
            "all_event_observability":len(ledger),
            "matched_pair_horizon_rows":len(paired),
            "per_code":stock_totals,
            "matched_diagnostic_groups":results,
            **{k:False for k in UNVERIFIED},
        }
        output={
            "all_2232_signal_observed_horizon_quality.csv":csv_encode(EVENT_COLS,ledger),
            "original_matched_pair_observed_horizon_quality.csv":csv_encode(PAIRED_COLS,paired),
            "quality_gate.json":canonical_json({
                "status":"STOP_REVIEW_REQUIRED","errors":[],
                "source_archives_independently_replayed":True,
                "not_market_sessions_or_market_fill_evidence":True,
                "not_investable_backtest":True,
                "source_6149_2008_risk_not_backdated":True,
                "research_only":True,
            }),
        }
        report["derived_csv_sha256"]={k:digest(v) for k,v in output.items() if k.endswith(".csv")}
        report["derived_csv_bytes"]={k:len(v) for k,v in output.items() if k.endswith(".csv")}
        output["manifest.json"]=canonical_json(report)
    return output


def main():
    a=argparse.ArgumentParser()
    a.add_argument("--cohort-zip",type=Path,required=True)
    a.add_argument("--source-zip",type=Path,required=True)
    a.add_argument("--pairs-zip",type=Path,required=True)
    a.add_argument("--out",type=Path,required=True)
    a.add_argument("--verify",action="store_true")
    x=a.parse_args()
    result=compute(x.cohort_zip.read_bytes(),x.source_zip.read_bytes(),x.pairs_zip.read_bytes())
    if x.verify:
        for name,contents in result.items():
            file=x.out/name
            if file.is_symlink() or not file.is_file() or file.read_bytes()!=contents:
                raise ValueError("Independent exact original archive/session audit replay mismatched: "+name)
    else:
        x.out.mkdir(parents=True,exist_ok=False)
        for name,contents in result.items():
            (x.out/name).write_bytes(contents)
    m=json.loads(result["manifest.json"])
    print(json.dumps({
        "state":m["state"],
        "original_events":m["original_source_red_2x_events"],
        "all_event_horizon_rows":m["all_event_observability"],
        "matched_horizon_rows":m["matched_pair_horizon_rows"],
        "6149":m["per_code"]["6149"],
        "gap10_ALL_Tplus5":m["matched_diagnostic_groups"]["gap10|ALL_EVENTS|tplus5"],
        "quality_status":"STOP_REVIEW_REQUIRED","verification":x.verify,
    },ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
