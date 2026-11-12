"""PRIVATE archival 16-code continuity REVIEW + FOUR dated corporate action cases.

This is an AFTER-OUTCOME research-source QA diagnosis, not an original signal,
not a certified complete issuer-day master, not adjusted PnL. Source originals
and all pre-existing matched controls are independently replayed; 13 gaps are
review LEADS, not proof of corporate action or bad provider prices.

No network, no paid dataset, no permitted modification to production scanner.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import statistics
import tempfile
from datetime import date
from pathlib import Path

from research_backtest.historic_exit_sixteen_tminus1_controls import (
    COLUMNS, PAIR_COLUMNS, GROUPS, GAPS, HORIZONS, csv_encode, cluster_keep,
    PRICE_SOURCE_ZIP_SHA256, unpack_pinned_price_archive,
    replay as independent_original_price_replay, canonical_json, digest,
)
from research_backtest.historic_exit_sixteen_price_coverage import (
    COHORT_ARCHIVE_SHA, verified_cohort_zip,
)
from research_backtest.historic_sixteen_outlier_robustness import (
    ZIP_SHA as MATCHED_ZIP_SHA, archive as verified_original_pair_ledger,
)

STATE = "HISTORIC_16_GAP_REVIEW_AND_FOUR_NOTICE_BASED_ECONOMIC_ENTITLEMENT_CASES_ONLY"
# Evidence quality is deliberately explicit. NO source is a complete original
# MOPS/venue PIT register. No outcome-based adoption of undisclosed adjustments.
CASES = (
    dict(code="3682", effective="2020-01-20", prior="2020-01-08",
         shares=0.65543142, cash=0.0, kind="loss_covering_capital_reduction",
         notice="REPRODUCED_ISSUER_EXCHANGE_NOTICE",
         source="https://news.cnyes.com/news/id/4424911",
         before_close=6.95, after_open=10.05),
    dict(code="4725", effective="2020-07-20", prior="2020-07-08",
         shares=0.4521275, cash=0.0, kind="loss_covering_capital_reduction",
         notice="REPRODUCED_ISSUER_EXCHANGE_NOTICE_PRIOR_PR71",
         source="https://news.cnyes.com/news/id/4494785",
         before_close=6.62, after_open=16.10),
    dict(code="4803", effective="2020-11-03", prior="2020-11-02",
         shares=1.5, cash=0.6, kind="share_0.5_plus_cash_dividend_0.6",
         notice="REPRODUCED_ISSUER_DATED_2020_10_05",
         source="https://tw.news.yahoo.com/%E5%85%AC%E5%91%8A-vhq-ky108%E5%B9%B4%E5%BA%A6%E7%9B%88%E9%A4%98%E5%88%86%E6%B4%BE%E9%99%A4%E6%AC%8A%E9%99%A4%E6%81%AF%E5%9F%BA%E6%BA%96%E6%97%A5%E5%8F%8A%E7%9B%B8%E9%97%9C%E4%BA%8B%E5%AE%9C-072152380.html",
         before_close=58.9, after_open=39.9),
    dict(code="4947", effective="2016-08-19", prior="2016-08-18",
         shares=1.2, cash=6.0, kind="share_0.2_plus_cash_dividend_6",
         notice="SECONDARY_HISTORIC_DIVIDEND_SCHEDULE_PRIMARY_NOT_YET_OBTAINED",
         source="https://goodinfo.tw/tw/StockDividendSchedule.asp?STOCK_ID=4947",
         before_close=262.0, after_open=214.5),
)
GAP_COLS = (
    "stock_id", "prior_date", "next_observed_date", "calendar_days_between",
    "prior_close", "next_open", "unadjusted_gap_open_pct",
    "screen_rule", "classification", "dated_notice_uri", "note",
    "gap10_matched_positions_crossing_tplus10",
)
SIGNAL_COLS = (
    "stock_id", "event_day", "horizon", "entry_observed_day",
    "exit_observed_day", "action_date", "notice_quality",
    "old_unadjusted_gross", "one_case_entitlement_gross",
    "gross_difference_pp", "action_shares_per_old", "cash_receivable_per_old",
)
MATCH_COLS = (
    "group", "stock_id", "event_day", "control_day", "horizon",
    "action_date", "event_crossed", "control_crossed",
    "original_difference_pp", "one_case_difference_pp",
)
GAP_ABS_SINGLE = .18
GAP_LONG_DAYS = 8
GAP_LONG_ABS = .08
LIMITS = (
    "issuer_pit_exchange_venue_common_share_master_verified",
    "complete_16_code_corporate_action_register_verified",
    "all_price_adjusted_and_cashflow_paid",
    "economic_entitlement_is_market_sellable_at_tplusH",
    "trade_fills_broker_costs_and_tradeable_net_profit_verified",
    "historical_2006_2025_full_twse_tpex_market_backtest_valid",
    "all_notice_reproductions_original_primary_mops_verified",
    "finmind_free_licensed_for_commercial_public_raw_distribution",
)


def parse_csv(blob):
    return list(csv.DictReader(io.StringIO(blob.decode("utf-8"), newline="")))


def date_diff(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def gap_candidate(prev_close, next_open, prior, after):
    if min(prev_close, next_open) <= 0 or not all(
        math.isfinite(x) for x in (prev_close, next_open)
    ):
        raise ValueError("Invalid archived OHLCV gap values")
    d = date_diff(prior, after)
    if d < 1:
        raise ValueError("Source bars not strictly ordered")
    abs_gap = abs(next_open / prev_close - 1)
    if abs_gap + 1e-12 >= GAP_ABS_SINGLE:
        return "ABS_OPEN_TO_PREV_CLOSE_GE_18PCT"
    if d >= GAP_LONG_DAYS and abs_gap + 1e-12 >= GAP_LONG_ABS:
        return "CALENDAR_GE8_AND_ABS_OPEN_GAP_GE8PCT"
    return None


def economic_scenario(entry, exit_price, entry_day, exit_day, code):
    """Not sellable PnL: credited shares and div cash are entitlement scenarios.

    For the four REVIEW cases only. Never infer an action from a price jump.
    """
    if any(not isinstance(x, (float, int)) or not math.isfinite(x) or x <= 0
           for x in (entry, exit_price)):
        raise ValueError("Invalid source prices")
    if entry_day > exit_day:
        raise ValueError("Entry after exit")
    r = 1.0
    cash = 0.0
    crosses = []
    for a in CASES:
        if a["code"] == code and entry_day < a["effective"] <= exit_day:
            # Additional cases for same issuer would require ordered corporate
            # action cash-flow accounting, so fail closed instead of guessing.
            if crosses:
                raise ValueError("Multiple unsupported corporate actions in one hold")
            r = a["shares"]
            cash = a["cash"]
            crosses.append(a)
    if not crosses:
        return exit_price / entry - 1, None
    return (exit_price * r + cash) / entry - 1, crosses[0]


def read_bars(root, source_manifest):
    by_code = {}
    for item in source_manifest["quality"]:
        code = item["stock_id"]
        if code in by_code:
            raise ValueError("Duplicate ticker episode: cannot join by code")
        row_meta = item.get("normalized_price")
        if row_meta is None:
            bars = []
        else:
            blob = (root / row_meta["path"]).read_bytes()
            if (digest(blob) != row_meta["sha256"]
                or len(blob) != row_meta["bytes"]):
                raise ValueError("Frozen original normalized price CSV altered")
            bars = parse_csv(blob)
            if len(bars) != item["valid_bars"]:
                raise ValueError("Source bar-count disagreement")
            bars = [
                dict(date=r["date"], open=float(r["open"]), close=float(r["close"]),
                     stock_id=r["stock_id"])
                for r in bars
            ]
        if any(row["stock_id"] != code for row in bars):
            raise ValueError("Wrong source code")
        if any(a["date"] >= b["date"] for a,b in zip(bars,bars[1:])):
            raise ValueError("Source bar ordering or duplicated date")
        by_code[code] = bars
    if len(by_code) != 16 or sum(len(x) for x in by_code.values()) != 26363:
        raise ValueError("Original 16-code valid price denominator is different")
    return by_code


def verify_documented_dates(by_code):
    for a in CASES:
        b = by_code[a["code"]]
        pos = {x["date"]: i for i,x in enumerate(b)}
        x,y = a["prior"],a["effective"]
        if (x not in pos or y not in pos or
            pos[y] != pos[x]+1 or
            not math.isclose(b[pos[x]]["close"],a["before_close"],abs_tol=1e-9) or
            not math.isclose(b[pos[y]]["open"],a["after_open"],abs_tol=1e-9)):
            raise ValueError("Documented corporate-action dates and original price bars mismatch: " + a["code"])


def candidate_gaps(by_code, original_pairs):
    matched_all = [p for p in original_pairs if
                   p["group"]=="ALL_EVENTS" and p["match_status"]=="MATCHED"]
    out = []
    case_by_day = {(a["code"],a["prior"],a["effective"]): a for a in CASES}
    for code,bars in sorted(by_code.items()):
        for i in range(1,len(bars)):
            prev,cur=bars[i-1],bars[i]
            rule=gap_candidate(prev["close"],cur["open"],prev["date"],cur["date"])
            if rule is None:
                continue
            a=case_by_day.get((code,prev["date"],cur["date"]))
            crossing_pair_count=0
            for p in matched_all:
                if p["stock_id"] != code: continue
                for which in ("event","control"):
                    j=int(p["t_index"] if which=="event" else p["control_t_index"])
                    if j+10 < len(bars) and (
                        bars[j+1]["date"] < cur["date"] <= bars[j+10]["date"]
                    ):
                        crossing_pair_count += 1
            out.append({
                "stock_id":code,"prior_date":prev["date"],
                "next_observed_date":cur["date"],
                "calendar_days_between":date_diff(prev["date"],cur["date"]),
                "prior_close":prev["close"],"next_open":cur["open"],
                "unadjusted_gap_open_pct":round(100*(cur["open"]/prev["close"]-1),6),
                "screen_rule":rule,
                "classification":("DOCUMENTED_FOUR_CASE_NOTICE_NOT_ALL_ACTIONS"
                                  if a else "UNRESOLVED_NO_ACTION_INFERRED"),
                "dated_notice_uri":a["source"] if a else "",
                "note":a["kind"] if a else
                    "May be holiday closure, halt, market move, issuer/code change or unknown action",
                "gap10_matched_positions_crossing_tplus10":crossing_pair_count,
            })
    out.sort(key=lambda x:(-abs(x["unadjusted_gap_open_pct"]),
                            x["stock_id"],x["next_observed_date"]))
    if len(out)!=13 or sum(x["classification"].startswith("DOCUMENTED") for x in out)!=4:
        raise ValueError("13 fixed gap reviews/4 sourced cases changed; fail closed")
    return out


def scenario_pair(p, by_code, h):
    """Replay both matched arms on the ORIGINAL observed T+1 to T+H rows."""
    code=p["stock_id"]
    bars=by_code[code]
    values={}
    for arm in ("event","control"):
        ix=int(p["t_index"] if arm=="event" else p["control_t_index"])
        if ix+1>=len(bars) or ix+h>=len(bars):
            raise ValueError("Previously MATCHED leg has missing observed source horizon")
        day=p["event_day"] if arm=="event" else p["control_day"]
        if bars[ix]["date"]!=day:
            raise ValueError("Original matched code/day does not equal archived price row")
        pre=float(p[f"{arm}_tplus{h}_gross"])
        observed=bars[ix+h]["close"]/bars[ix+1]["open"]-1
        if not math.isclose(pre,observed,abs_tol=1e-9,rel_tol=0):
            raise ValueError("Original matched gross not reproduced by price archive")
        scenario,action=economic_scenario(
            bars[ix+1]["open"],bars[ix+h]["close"],
            bars[ix+1]["date"],bars[ix+h]["date"],code
        )
        values[arm]=(pre,scenario,action)
    original_delta=float(p[f"difference_tplus{h}_percentage_points"])
    if not math.isclose(original_delta,100*(values["event"][0]-values["control"][0]),
                        abs_tol=1e-6,rel_tol=0):
        raise ValueError("Original difference not reproduced")
    return values,original_delta,100*(values["event"][1]-values["control"][1])


def compute(price_zip,cohort_zip,matched_zip):
    if (digest(price_zip)!=PRICE_SOURCE_ZIP_SHA256 or
        digest(cohort_zip)!=COHORT_ARCHIVE_SHA or
        digest(matched_zip)!=MATCHED_ZIP_SHA):
        raise ValueError("One of THREE immutable private original ZIP SHA256s is wrong")
    verified_cohort_zip(cohort_zip)
    original_report, saved_events, saved_pairs=verified_original_pair_ledger(matched_zip)
    with tempfile.TemporaryDirectory(prefix="tw-volume-16-action-cases-") as temp:
        root=Path(temp)/"original_private"
        root.mkdir()
        unpack_pinned_price_archive(price_zip,root)
        source_manifest,events,pairs=independent_original_price_replay(root,cohort_zip)
        if (len(events)!=2232 or len(pairs)!=3371
            or csv_encode(COLUMNS,events)!=csv_encode(COLUMNS,saved_events)
            or csv_encode(PAIR_COLUMNS,pairs)!=csv_encode(PAIR_COLUMNS,saved_pairs)
            or original_report["summary"]!=source_manifest["summary"]):
            raise ValueError("Original full 16-provider price vs matched ledgers don't replay")
        bars=read_bars(root,json.loads((root/"manifest.json").read_bytes()))
        verify_documented_dates(bars)
        gap_rows=candidate_gaps(bars,pairs)
        event_case_rows=[]
        for e in events:
            code=e["stock_id"]
            if code not in {a["code"] for a in CASES}: continue
            ix=int(e["t_index"])
            b=bars[code]
            if b[ix]["date"]!=e["event_day"]:
                raise ValueError("Original event date not matching price")
            for h in HORIZONS:
                if ix+h>=len(b):
                    continue
                original=e[f"event_tplus{h}_gross"]
                if original is None:
                    raise ValueError("Present source forward bars but missing archived gross")
                observed=b[ix+h]["close"]/b[ix+1]["open"]-1
                if not math.isclose(float(original),observed,rel_tol=0,abs_tol=1e-9):
                    raise ValueError("Original signal quote forward return not reproducible")
                scenario,action=economic_scenario(
                    b[ix+1]["open"],b[ix+h]["close"],
                    b[ix+1]["date"],b[ix+h]["date"],code)
                if action is not None:
                    event_case_rows.append({
                        "stock_id":code, "event_day":e["event_day"],
                        "horizon":h,"entry_observed_day":b[ix+1]["date"],
                        "exit_observed_day":b[ix+h]["date"],
                        "action_date":action["effective"],
                        "notice_quality":action["notice"],
                        "old_unadjusted_gross":observed,
                        "one_case_entitlement_gross":scenario,
                        "gross_difference_pp":100*(scenario-observed),
                        "action_shares_per_old":action["shares"],
                        "cash_receivable_per_old":action["cash"],
                    })
        event_case_rows.sort(key=lambda r:(r["stock_id"],r["event_day"],r["horizon"]))
        # Controls and original matched set unchanged. A matched control can be
        # reused between different overlapping pattern groups; report as such.
        computed={}
        changed_pair_rows=[]
        for p in pairs:
            if p["match_status"]!="MATCHED":continue
            for h in HORIZONS:
                arms,original,new=scenario_pair(p,bars,h)
                key=(p["group"],p["stock_id"],p["event_day"],h)
                computed[key]=(original,new,
                               arms["event"][2],arms["control"][2])
                if arms["event"][2] is not None or arms["control"][2] is not None:
                    changed_pair_rows.append({
                        "group":p["group"],"stock_id":p["stock_id"],
                        "event_day":p["event_day"],"control_day":p["control_day"],
                        "horizon":h,
                        "action_date":(arms["event"][2] or arms["control"][2])["effective"],
                        "event_crossed":arms["event"][2] is not None,
                        "control_crossed":arms["control"][2] is not None,
                        "original_difference_pp":original,
                        "one_case_difference_pp":new,
                    })
        changed_pair_rows.sort(key=lambda r:(r["group"],r["stock_id"],r["event_day"],r["horizon"]))
        summary={}
        for gap in GAPS:
            retained=cluster_keep(events,gap)
            for group in GROUPS:
                valid=[p for p in pairs if p["group"]==group
                       and p["match_status"]=="MATCHED"
                       and (p["stock_id"],p["event_day"]) in retained]
                for h in HORIZONS:
                    values=[computed[(p["group"],p["stock_id"],p["event_day"],h)]
                            for p in valid]
                    expected=original_report["summary"]["groups"][f"gap{gap}|{group}"][
                        f"tplus{h}"]
                    if len(values)!=expected["paired_n"]:
                        raise ValueError("Original matched cluster denominator changed")
                    old=statistics.mean(x[0] for x in values) if values else None
                    new=statistics.mean(x[1] for x in values) if values else None
                    if ((old is None)!=(expected["difference_event_minus_control_pp"] is None)
                        or (old is not None and abs(old-expected["difference_event_minus_control_pp"])>2e-6)):
                        raise ValueError("Original matched mean changed prior to 4 known scenarios")
                    summary[f"gap{gap}|{group}|tplus{h}"]={
                        "matched_n_original_unchanged":len(values),
                        "event_control_pair_horizons_cross_four_known_actions":sum(
                            x[2] is not None or x[3] is not None for x in values),
                        "original_paired_difference_pp":round(old,6) if old is not None else None,
                        "four_case_entitlement_paired_difference_pp":round(new,6)
                            if new is not None else None,
                        "difference_from_scenario_pp":round(new-old,6)
                            if old is not None else None,
                    }
        if not any(x["stock_id"]=="4725" and x["horizon"]==5
                   and x["event_day"]=="2020-07-03" for x in event_case_rows):
            raise ValueError("Previously documented 4725 crossing lost")
        if not all(any(x["stock_id"]==code for x in gap_rows)
                   for code in ("3682","4725","4803","4947","6149")):
            raise ValueError("Important four cases or 6149 unresolved gap lost")
        # Previously established PR #71 comparison must NOT drift.
        fvg=summary["gap10|bullish_fvg|tplus5"]
        all5=summary["gap10|ALL_EVENTS|tplus5"]
        if (fvg["matched_n_original_unchanged"]!=9
            or abs(fvg["four_case_entitlement_paired_difference_pp"]-2.120373)>0.00001
            or all5["matched_n_original_unchanged"]!=290
            or abs(all5["four_case_entitlement_paired_difference_pp"]-1.036099)>0.00001):
            raise ValueError("Documented 4725 prior matched sensitivity changed unexpectedly")
        doc_counts={a["code"]:sum(x["stock_id"]==a["code"] for x in event_case_rows)
                    for a in CASES}
        manifest={
            "schema_version":1, "state":STATE,
            "source_price_sha256":PRICE_SOURCE_ZIP_SHA256,
            "source_cohort_sha256":COHORT_ARCHIVE_SHA,
            "source_matched_sha256":MATCHED_ZIP_SHA,
            "source_full_independent_replay":True,
            "case_methodology_frozen_before_this_replay":True,
            "classification_is_posthoc_data_quality_review_only":True,
            "no_new_provider_or_paid_requests":True,
            "finmind_free_private_noncommercial_only":True,
            "original_valid_bars":26363,
            "original_signals_unchanged":len(events),
            "original_pair_pattern_group_rows_unchanged":len(pairs),
            "review_candidates":len(gap_rows),
            "documented_action_candidate_gaps":sum(x["classification"].startswith("DOCUMENTED") for x in gap_rows),
            "unresolved_candidate_gaps":sum(x["classification"].startswith("UNRESOLVED") for x in gap_rows),
            "documented_case_event_horizon_rows":len(event_case_rows),
            "documented_case_event_horizon_by_stock":doc_counts,
            "documented_case_matched_group_horizon_rows":len(changed_pair_rows),
            "four_historical_cases_with_evidence":list(CASES),
            "cash_is_accrued_receivable_not_paid_until_recorded_payday":True,
            "bonus_shares_may_not_be_tradeable_on_first_ex_date":True,
            "earnings_adjustments_on_other_16_code_dates_NOT_VERIFIED":True,
            "no_assertion_of_out_of_sample_stability":True,
            "paired_sensitivity":summary,
            **{f:False for f in LIMITS},
        }
        output={
            "candidate_price_discontinuity_review.csv":csv_encode(GAP_COLS,gap_rows),
            "dated_case_signal_entitlements.csv":csv_encode(SIGNAL_COLS,event_case_rows),
            "dated_case_matched_pairs.csv":csv_encode(MATCH_COLS,changed_pair_rows),
            "manifest.json":canonical_json(manifest),
            "quality_gate.json":canonical_json({
                "status":"STOP_REVIEW_REQUIRED","errors":[],
                "all_16_raw_provider_histories_replayed":True,
                "original_signal_and_control_ledger_byte_exact":True,
                "full_adjusted_executable_PnL":False,
                "all_issuer_PIT_and_rights_verified":False,
                "allowed_production_deploy":False,
            }),
        }
        for k,v in list(output.items()):
            if k.endswith(".csv"):
                manifest.setdefault("derived_csv_sha256",{})[k]=digest(v)
                manifest.setdefault("derived_csv_bytes",{})[k]=len(v)
        output["manifest.json"]=canonical_json(manifest)
    return output


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source-zip",type=Path,required=True)
    p.add_argument("--cohort-zip",type=Path,required=True)
    p.add_argument("--pairs-zip",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    files=compute(a.source_zip.read_bytes(),a.cohort_zip.read_bytes(),
                  a.pairs_zip.read_bytes())
    if a.verify:
        for name,blob in files.items():
            f=a.out/name
            if f.is_symlink() or not f.is_file() or f.read_bytes()!=blob:
                raise ValueError("Independent four-case historical source replay changed "+name)
    else:
        a.out.mkdir(parents=True,exist_ok=False)
        for name,blob in files.items():
            (a.out/name).write_bytes(blob)
    m=json.loads(files["manifest.json"])
    print(json.dumps({
        "state":m["state"],"valid_bars":m["original_valid_bars"],
        "review_candidates":m["review_candidates"],
        "documented_action_candidates":m["documented_action_candidate_gaps"],
        "unresolved_gaps":m["unresolved_candidate_gaps"],
        "original_signals":m["original_signals_unchanged"],
        "case_signal_horizon_rows":m["documented_case_event_horizon_rows"],
        "case_counts_by_stock":m["documented_case_event_horizon_by_stock"],
        "matched_group_horizon_rows":m["documented_case_matched_group_horizon_rows"],
        "all_tplus5_gap10":m["paired_sensitivity"]["gap10|ALL_EVENTS|tplus5"],
        "verification":a.verify,"quality":"STOP_REVIEW_REQUIRED",
    },ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
