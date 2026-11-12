"""One DISCLOSED 4725 capital-reduction bridge across 2020-07-20.

Research-only / offline / private FinMind Free NONCOMMERCIAL data.
Everything else remains unadjusted & uncertified. NEVER call this a
company-level PIT, all-corporate-action adjusted or executable backtest.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import statistics
import tempfile
from pathlib import Path

from research_backtest.historic_exit_sixteen_tminus1_controls import (
    COLUMNS, PAIR_COLUMNS, GROUPS, GAPS, HORIZONS,
    PRICE_SOURCE_ZIP_SHA256, unpack_pinned_price_archive,
    replay as replay_original_price, csv_encode, cluster_keep,
)
from research_backtest.historic_exit_sixteen_price_coverage import (
    COHORT_ARCHIVE_SHA, verified_cohort_zip, canonical_json, digest,
)
from research_backtest.historic_sixteen_outlier_robustness import (
    ZIP_SHA as ORIGINAL_MATCHED_ZIP_SHA, archive as replay_original_pairs,
)

STATE = "ONE_VERIFIED_HISTORIC_4725_REDUCTION_CASE_BRIDGE_NOT_FULLY_ADJUSTED"
STOCK = "4725"
LAST_OLD_DAY = "2020-07-08"
HALT_START = "2020-07-09"
HALT_END = "2020-07-17"
NEW_FIRST_DAY = "2020-07-20"
SHARE_RETENTION = 0.4521275
PRICE_SOURCE_RUN = 43205148964
PAIRS_RUN = 43213467368
LIMITS = (
    "entire_market_2006_2025_historic_pit_ordinary_stock_universe_verified",
    "all_16_code_complete_corporate_action_history_verified",
    "all_positions_price_and_share_cashflow_adjusted",
    "real_market_session_order_fill_verified",
    "causal_volume_edge_or_investable_net_profit_verified",
    "commercial_source_usage_authorized",
)
AUDIT_COLS = (
    "group", "stock_id", "event_day", "control_day", "horizon",
    "event_entry_day", "event_exit_day", "control_entry_day", "control_exit_day",
    "event_crosses_known_reduction", "control_crosses_known_reduction",
    "event_original_gross", "event_one_case_gross",
    "control_original_gross", "control_one_case_gross",
    "pair_original_difference_pp", "pair_one_case_difference_pp",
)


def ratio_adjusted_gross(entry_price, exit_price, *, entry_day, exit_day, code):
    """Share-economic-value gross for *one* known LOSS-COVERING exchange."""
    if not all(math.isfinite(x) and x > 0 for x in (entry_price, exit_price)):
        raise ValueError("Invalid observed quote for share bridge")
    if entry_day > exit_day:
        raise ValueError("Historical observed entry follows exit")
    crosses = code == STOCK and entry_day < NEW_FIRST_DAY <= exit_day
    # Only adjustment to new-shares-owned per old share at precisely known event.
    new_share_per_old = SHARE_RETENTION if crosses else 1.
    return exit_price * new_share_per_old / entry_price - 1, crosses


def bars_from_original(source_root):
    filename = source_root / "normalized" / "4725_2021-01-18.csv"
    rows = list(csv.DictReader(io.StringIO(filename.read_text("utf-8"), newline="")))
    if len(rows) != 1949:
        raise ValueError("Unexpected original 4725 valid-bar denominator")
    bars = [{**r, "open": float(r["open"]), "close": float(r["close"])} for r in rows]
    if len(set(b["date"] for b in bars)) != len(bars):
        raise ValueError("Ambiguous original dated 4725 bar history")
    day_index = {r["date"]: i for i, r in enumerate(bars)}
    for day, field, price in ((LAST_OLD_DAY, "close", 6.62),
                              (NEW_FIRST_DAY, "open", 16.1),
                              (NEW_FIRST_DAY, "close", 16.1),
                              ("2020-07-21", "close", 17.7)):
        if day not in day_index or not math.isclose(
            bars[day_index[day]][field], price, rel_tol=0, abs_tol=1e-9
        ):
            raise ValueError("Known company-action source quote no longer matches evidence")
    if any(HALT_START <= x["date"] <= HALT_END for x in bars):
        raise ValueError("Unexpected 4725 quote inside documented trading suspension")
    if not (day_index[LAST_OLD_DAY] + 1 == day_index[NEW_FIRST_DAY]):
        raise ValueError("Unexpected interim bar in documented 4725 suspension")
    return bars, day_index


def pair_leg(p, side, horizon, bars, index):
    """Independently replay BOTH legs with source original 4725 bars."""
    code = p["stock_id"]
    key = "event" if side == "event" else "control"
    raw = float(p[f"{key}_tplus{horizon}_gross"])
    if not math.isfinite(raw) or raw <= -1:
        raise ValueError("Matched original historical gross not finite")
    if code != STOCK:
        return raw, False, None, None
    idx = int(p["t_index"] if key == "event" else p["control_t_index"])
    date = p["event_day"] if key == "event" else p["control_day"]
    if date not in index or index[date] != idx or idx + horizon >= len(bars):
        raise ValueError("Matched original 4725 dated T index inconsistent with price archive")
    entry, exit = bars[idx + 1], bars[idx + horizon]
    expected_raw = exit["close"] / entry["open"] - 1
    if abs(expected_raw - raw) > 1e-10:
        raise ValueError("Original 4725 paired gross differs from independently checked price")
    corrected, crosses = ratio_adjusted_gross(
        entry["open"], exit["close"], entry_day=entry["date"],
        exit_day=exit["date"], code=STOCK
    )
    return corrected, crosses, entry["date"], exit["date"]


def compute(price_zip, cohort_zip, matched_zip):
    if digest(price_zip) != PRICE_SOURCE_ZIP_SHA256:
        raise ValueError("Original provider price ZIP SHA256 changed")
    if digest(cohort_zip) != COHORT_ARCHIVE_SHA:
        raise ValueError("Original 16-code frozen selection ZIP SHA256 changed")
    if digest(matched_zip) != ORIGINAL_MATCHED_ZIP_SHA:
        raise ValueError("Original matched-pair ZIP SHA256 changed")
    # No trust in the three ZIPs solely because their filenames appear right.
    verified_cohort_zip(cohort_zip)
    original_pair_manifest, original_event_rows, original_pair_rows = replay_original_pairs(matched_zip)
    with tempfile.TemporaryDirectory(prefix="tw-volume-4725-one-case-") as directory:
        root = Path(directory) / "archived-original-price"
        root.mkdir()
        unpack_pinned_price_archive(price_zip, root)
        price_manifest, reconstructed_events, reconstructed_pairs = replay_original_price(root, cohort_zip)
        if (len(reconstructed_events) != 2232 or len(reconstructed_pairs) != len(original_pair_rows)
            or csv_encode(COLUMNS, reconstructed_events) != csv_encode(COLUMNS, original_event_rows)
            or csv_encode(PAIR_COLUMNS, reconstructed_pairs) != csv_encode(PAIR_COLUMNS, original_pair_rows)
            or original_pair_manifest["summary"] != price_manifest["summary"]
            or original_pair_manifest["source_zip_sha256"] != PRICE_SOURCE_ZIP_SHA256):
            raise ValueError("Two independently archived source inventories/pair CSVs fail exact replay")
        bars, ix = bars_from_original(root)
        # All read and recomputation is complete before treating any observed returns.
        events = reconstructed_events
        pair_rows = reconstructed_pairs
        case_rows = []
        totals = {}
        for p in pair_rows:
            if p["match_status"] != "MATCHED":
                continue
            for horizon in HORIZONS:
                eg, ec, ed1, ed2 = pair_leg(p, "event", horizon, bars, ix)
                cg, cc, cd1, cd2 = pair_leg(p, "control", horizon, bars, ix)
                orig_diff = float(p[f"difference_tplus{horizon}_percentage_points"])
                original_eg = float(p[f"event_tplus{horizon}_gross"])
                original_cg = float(p[f"control_tplus{horizon}_gross"])
                if abs(orig_diff - 100 * (original_eg - original_cg)) > 1e-7:
                    raise ValueError("Original prior matched pair difference was not reproducible")
                key = (p["group"], p["stock_id"], p["event_day"])
                cell = {
                    "group": p["group"], "stock_id": p["stock_id"],
                    "event_day": p["event_day"], "control_day": p["control_day"],
                    "horizon": horizon,
                    "event_entry_day": ed1 or "", "event_exit_day": ed2 or "",
                    "control_entry_day": cd1 or "", "control_exit_day": cd2 or "",
                    "event_crosses_known_reduction": bool(ec),
                    "control_crosses_known_reduction": bool(cc),
                    "event_original_gross": original_eg, "event_one_case_gross": eg,
                    "control_original_gross": original_cg, "control_one_case_gross": cg,
                    "pair_original_difference_pp": orig_diff,
                    "pair_one_case_difference_pp": 100 * (eg - cg),
                }
                totals[(key, horizon)] = cell
                if ec or cc:
                    case_rows.append(cell)
        if not case_rows:
            raise ValueError("Known actual 4725 source bridge was unexpectedly absent")
        summary = {}
        for gap in GAPS:
            keep = cluster_keep(events, gap) # original 2,232 pre-registered events
            for group in GROUPS:
                pair_group = [p for p in pair_rows if p["group"] == group
                              and p["match_status"] == "MATCHED"
                              and (p["stock_id"], p["event_day"]) in keep]
                for horizon in HORIZONS:
                    selected = [totals[((p["group"], p["stock_id"], p["event_day"]), horizon)]
                                for p in pair_group]
                    originals = [x["pair_original_difference_pp"] for x in selected]
                    ones = [x["pair_one_case_difference_pp"] for x in selected]
                    reference = original_pair_manifest["summary"]["groups"][
                        f"gap{gap}|{group}"][f"tplus{horizon}"]
                    if (len(selected) != reference["paired_n"] or
                        (reference["difference_event_minus_control_pp"] is None) != (not selected)):
                        raise ValueError("Original cluster-pair denominators changed")
                    if selected and abs(statistics.mean(originals) -
                                        reference["difference_event_minus_control_pp"]) > 2e-6:
                        raise ValueError("Archived original cluster aggregate failed replay")
                    key = f"gap{gap}|{group}|tplus{horizon}"
                    summary[key] = {
                        "paired_n_unmodified": len(selected),
                        "pairs_crossing_documented_4725_reduction": sum(
                            x["event_crosses_known_reduction"] or
                            x["control_crosses_known_reduction"] for x in selected),
                        "raw_original_mean_pair_difference_pp": round(statistics.mean(originals), 6)
                            if originals else None,
                        "one_known_action_only_mean_pair_difference_pp": round(statistics.mean(ones), 6)
                            if ones else None,
                        "change_due_to_one_documented_reduction_pp": round(
                            statistics.mean(ones) - statistics.mean(originals), 6)
                            if ones else None,
                    }
        known_4725 = [r for r in case_rows if r["group"] == "bullish_fvg"
                       and r["event_day"] == "2020-07-03" and r["horizon"] == 5]
        if len(known_4725) != 1 or not known_4725[0]["event_crosses_known_reduction"]:
            raise ValueError("Original July-03 FVG extreme contribution missing")
        if abs(known_4725[0]["event_one_case_gross"] -
               (17.7 * SHARE_RETENTION / 7.05 - 1)) > 1e-10:
            raise ValueError("Exact disclosed 4725 new-share conversion ratio not applied")
        if not math.isclose(SHARE_RETENTION, 132009925 / 291975000, rel_tol=0, abs_tol=1e-7):
            raise ValueError("Documented issued-share denominator ratio inconsistent")
        manifest = {
            "schema_version": 1, "state": STATE,
            "source_replay_verified_against_three_original_archives": True,
            "original_16_price_zip_sha256": PRICE_SOURCE_ZIP_SHA256,
            "original_frozen_cohort_zip_sha256": COHORT_ARCHIVE_SHA,
            "original_matched_pair_zip_sha256": ORIGINAL_MATCHED_ZIP_SHA,
            "last_old_trading_day": LAST_OLD_DAY,
            "documented_suspension_from": HALT_START,
            "documented_suspension_through": HALT_END,
            "new_first_trading_day": NEW_FIRST_DAY,
            "new_share_per_old_share": SHARE_RETENTION,
            "company_and_action": "4725 信昌化 / loss-covering capital reduction, historical 2020-07-20",
            "evidence": [
                {"class": "reproduced company disclosure", "published": "2020-05-18",
                 "uri": "https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2020%2F05%2F18+18%3A54%3A24&STOCK_ID=4725&SUBJECT=%E5%85%AC%E5%91%8A%E6%9C%AC%E5%85%AC%E5%8F%B8%E8%A8%82%E5%AE%9A%E6%B8%9B%E8%B3%87%E5%9F%BA%E6%BA%96%E6%97%A5%E6%9A%A8%E6%8F%9B%E8%82%A1%E4%BD%9C%E6%A5%AD%E8%A8%88%E7%95%AB"},
                {"class": "reproduced official issuer listing notice", "published": "2020-06-18",
                 "uri": "https://news.cnyes.com/news/id/4494785"},
                {"class": "TWSE reference-price formula", "published": "archived-methodology",
                 "uri": "https://www.twse.com.tw/zh/announcement/reduction/twtauu.html"},
            ],
            "case_identified_after_not_before_looking_at_outcome": True,
            "calculation": "Apply new-share-per-old-share only if T+1-open date < 2020-07-20 <= T+H close date",
            "first_original_signals_and_matching_unchanged": True,
            "original_signals": len(events),
            "case_only_recomputed_crossing_pair_horizon_rows": len(case_rows),
            "all_others_remain_UNADJUSTED_and_uncertified": True,
            "results_are_descriptive_whatif_not_executable_trades": True,
            "finmind_free_private_noncommercial_only": True,
            "summary": summary,
            **{flag: False for flag in LIMITS},
        }
        csv_blob = csv_encode(AUDIT_COLS, case_rows)
        manifest["changed_pair_horizon_csv_sha256"] = digest(csv_blob)
        manifest["changed_pair_horizon_csv_bytes"] = len(csv_blob)
        result = {
            "manifest.json": canonical_json(manifest),
            "4725_known_reduction_affected_pairs.csv": csv_blob,
            "quality_gate.json": canonical_json({
                "status": "STOP_REVIEW_REQUIRED", "errors": [],
                "replayed_three_original_archives": True,
                "only_one_issuer_action_case_adjusted": True,
                "no_full_market_backtest_or_complete_adjusted_profit": True,
                "can_use_for_trading": False,
            }),
        }
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--source-price-zip", type=Path, required=True)
    p.add_argument("--cohort-zip", type=Path, required=True)
    p.add_argument("--matched-zip", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    files = compute(a.source_price_zip.read_bytes(), a.cohort_zip.read_bytes(),
                    a.matched_zip.read_bytes())
    if a.verify:
        for filename, expected in files.items():
            f = a.out / filename
            if f.is_symlink() or not f.is_file() or f.read_bytes() != expected:
                raise ValueError("4725 historical disclosed ratio correction rerun differs " + filename)
    else:
        a.out.mkdir(parents=True, exist_ok=False)
        for filename, content in files.items():
            (a.out / filename).write_bytes(content)
    report = json.loads(files["manifest.json"])
    results = {k: report["summary"][k] for k in (
        "gap10|bullish_fvg|tplus5", "gap10|ALL_EVENTS|tplus5",
        "gap10|bullish_fvg|tplus3"
    )}
    print(json.dumps({
        "state": report["state"],
        "affected_pair_horizon_rows": report["case_only_recomputed_crossing_pair_horizon_rows"],
        "case_results": results,
        "verification": a.verify,
        "quality": "STOP_REVIEW_REQUIRED",
    }, sort_keys=True))


if __name__ == "__main__":
    main()
