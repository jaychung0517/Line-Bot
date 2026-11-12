"""Post-hoc robustness audit of PINNED 16-code matched-source outcomes.

Offline only: no new market download, no selection-rule fitting, no price-
adjustment claims. The 8% jump exclusion, trimmed means and leave-one-code
checks are EX-POST SENSITIVITIES; they are not trading filters or proof that
a discontinuity is a stock split/capital action.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import statistics
import zipfile
from collections import Counter
from pathlib import Path

from research_backtest.historic_exit_sixteen_tminus1_controls import (
    STATE as SOURCE_STATE, GROUPS, GAPS, HORIZONS, COLUMNS, PAIR_COLUMNS,
    LIMITS, cluster_keep, digest, canonical_json
)

ZIP_SHA = "c47f792d3e7cb14be0296f9950eb32e3168304c0ccd6d8cc8d90294dd0290b24"
PARENT_RUN = 43213467368
PARENT_ARTIFACT = 13942492513
STATE = "HISTORIC_16_SOURCE_ONLY_POSTHOC_PRICE_DISCONTINUITY_AND_INFLUENCE_SENSITIVITY"
FILES = frozenset({
    "manifest.json", "quality_gate.json", "event_tminus1_patterns.csv",
    "matched_nonspike_control_pairs.csv"
})
BLOCKED = (
    "historical_ordinary_issuer_and_pit_verified",
    "capital_action_adjusted_price_total_returns_verified",
    "source_license_for_commercial_scanner_verified",
    "realistic_execution_and_net_pnl_verified",
    "causal_16_code_edge_or_oos_validated",
    "full_market_twse_tpex_2006_2025_verified",
)


def archive(blob, expected_sha=ZIP_SHA):
    if not blob or len(blob) > 2_000_000 or digest(blob) != expected_sha:
        raise ValueError("Original 16-code pair ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        members = z.infolist()
        names = [x.filename for x in members]
        if (len(names) != 4 or set(names) != FILES or
            any(x.is_dir() or ((x.external_attr >> 16) & 0o170000) == 0o120000
                for x in members)):
            raise ValueError("Original pair artifact filenames/symlinks changed")
        contents = {n: z.read(n) for n in FILES}  # CRC verification
    manifest = json.loads(contents["manifest.json"])
    gate = json.loads(contents["quality_gate.json"])
    if (manifest.get("state") != SOURCE_STATE
        or manifest.get("source_run") != 43205148964
        or manifest.get("source_zip_sha256") != "5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
        or manifest.get("zero_new_provider_calls") is not True
        or manifest.get("finmind_free_private_noncommercial_only") is not True
        or any(manifest.get(k) is not False for k in LIMITS)
        or gate.get("status") != "STOP_REVIEW_REQUIRED"
        or gate.get("errors") != []
        or gate.get("original_archived_source_replayed") is not True
        or gate.get("full_market_backtest_complete") is not False
        or gate.get("executable_adjusted_profit_verified") is not False):
        raise ValueError("Original research source/rights/replay gate invalid")
    for kind, filename in (("event", "event_tminus1_patterns.csv"),
                           ("pair", "matched_nonspike_control_pairs.csv")):
        blobpart = contents[filename]
        if (manifest.get(kind + "_ledger_sha256") != digest(blobpart)
            or manifest.get(kind + "_ledger_bytes") != len(blobpart)):
            raise ValueError("Derived archived source CSV SHA256/size mutated")
    def parse(filename, fields):
        reader = csv.DictReader(io.StringIO(contents[filename].decode("utf-8"), newline=""))
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError("Pinned source CSV columns changed")
        return list(reader)
    events = parse("event_tminus1_patterns.csv", COLUMNS)
    pairs = parse("matched_nonspike_control_pairs.csv", PAIR_COLUMNS)
    summary = manifest.get("summary", {})
    if (len(events) != 2232 or
        summary.get("original_events") != len(events) or
        summary.get("source_strict_qa_events") != 1900 or
        summary.get("source_symbols_frozen") != 16 or
        summary.get("archived_valid_ohlcv_bars") != 26363 or
        summary.get("groups", {}).get("gap10|ALL_EVENTS", {}).get("matched_pairs") != 290):
        raise ValueError("Expected all 16-source original signal denominators")
    by_event = {}
    for e in events:
        key = (e["stock_id"], e["event_day"])
        if key in by_event:
            raise ValueError("Original event identity duplicate")
        e["t_index"] = int(e["t_index"])
        by_event[key] = e
    if Counter(e["stock_id"] for e in events) != Counter(summary["per_symbol_event_count"]):
        raise ValueError("Source symbol denominators changed")
    by_group = Counter()
    matches = Counter()
    pair_keys = set()
    for p in pairs:
        group = p["group"]
        key = (p["stock_id"], p["event_day"])
        if (group not in GROUPS or key not in by_event or
            (group, key) in pair_keys):
            raise ValueError("Unregistered group/duplicate or orphan pair")
        pair_keys.add((group, key))
        e = by_event[key]
        if int(p["t_index"]) != e["t_index"]:
            raise ValueError("Matched event T bar index modified")
        if group != "ALL_EVENTS" and e[group] != "True":
            raise ValueError("Pair label not a true T-1 pattern")
        if p["match_status"] not in (
            "MATCHED", "SOURCE_QA_EXCLUDED", "FORWARD_CENSORED_OR_INVALID", "NO_VALID_CONTROL"
        ):
            raise ValueError("Unrecognized historical match state")
        by_group[group] += 1
        if p["match_status"] == "MATCHED":
            matches[group] += 1
            if not p["control_day"] or p["control_forward_jump8_flag"] not in ("True", "False"):
                raise ValueError("Incomplete matched control source quality")
            if e["forward_price_jump_8pct_flag"] not in ("True", "False"):
                raise ValueError("Matched event missing forward quality flag")
            for h in HORIZONS:
                event_gross = float(p[f"event_tplus{h}_gross"])
                control_gross = float(p[f"control_tplus{h}_gross"])
                delta = float(p[f"difference_tplus{h}_percentage_points"])
                if not all(math.isfinite(x) for x in (event_gross, control_gross, delta)):
                    raise ValueError("Nonfinite paired return")
                if abs(delta - 100 * (event_gross - control_gross)) > 1e-6:
                    raise ValueError("Original pair difference not independently reproducible")
        elif p["control_day"] or p["control_t_index"]:
            raise ValueError("Unmatched row unexpectedly has assigned control")
    for group in GROUPS:
        original = summary["groups"][f"gap0|{group}"]
        if (original["original_signals_count"] != by_group[group]
            or original["matched_pairs"] != matches[group]):
            raise ValueError("Archived paired population does not reconcile")
    return manifest, events, pairs


def avg(values):
    return round(statistics.mean(values), 6) if values else None


def trimmed_10pct(values):
    """Posthoc symmetric 10% trim, only report when at least 20 matched pairs."""
    if len(values) < 20:
        return None
    sorted_values = sorted(values)
    k = int(len(sorted_values) * .1)
    return avg(sorted_values[k:len(sorted_values)-k])


def loo_range(pairs, h, mode):
    if len(pairs) < 20:
        return None
    buckets = {
        (r["stock_id"] if mode == "ticker" else (r["stock_id"], r["event_day"][:4]))
        for r in pairs
    }
    if len(buckets) < 3:
        return None
    diffs = []
    for key in buckets:
        remaining = [
            float(r[f"difference_tplus{h}_percentage_points"])
            for r in pairs
            if (r["stock_id"] if mode == "ticker"
                else (r["stock_id"], r["event_day"][:4])) != key
        ]
        if remaining:
            diffs.append(statistics.mean(remaining))
    return {"n_removed_groups": len(diffs),
            "min_difference_pp": round(min(diffs), 6),
            "max_difference_pp": round(max(diffs), 6)} if diffs else None


def summarize_group(pairs, events_by_key, h):
    original = [
        float(p[f"difference_tplus{h}_percentage_points"]) for p in pairs
    ]
    no_jump = [
        p for p in pairs
        if events_by_key[(p["stock_id"], p["event_day"])]["forward_price_jump_8pct_flag"] == "False"
        and p["control_forward_jump8_flag"] == "False"
    ]
    safe = [float(p[f"difference_tplus{h}_percentage_points"]) for p in no_jump]
    worst = max(
        pairs, key=lambda r: abs(float(r[f"difference_tplus{h}_percentage_points"]))
    ) if pairs else None
    return {
        "matched_pairs": len(pairs),
        "pairs_8pct_flagged_either_forward10_leg": len(pairs) - len(no_jump),
        "unflagged_sensitivity_pairs": len(no_jump),
        "original_mean_event_minus_control_pp": avg(original),
        "original_median_difference_pp": round(statistics.median(original), 6) if original else None,
        "unflagged_mean_difference_pp": avg(safe),
        "unflagged_median_difference_pp": round(statistics.median(safe), 6) if safe else None,
        "original_trimmed_10pct_pp": trimmed_10pct(original),
        "unflagged_trimmed_10pct_pp": trimmed_10pct(safe),
        "original_leave_one_ticker_out_pp": loo_range(pairs, h, "ticker"),
        "unflagged_leave_one_ticker_out_pp": loo_range(no_jump, h, "ticker"),
        "original_leave_one_ticker_year_out_pp": loo_range(pairs, h, "ticker_year"),
        "unflagged_leave_one_ticker_year_out_pp": loo_range(no_jump, h, "ticker_year"),
        "most_influential_absolute_pair": {
            "stock_id": worst["stock_id"], "event_day": worst["event_day"],
            "difference_event_minus_control_pp": round(
                float(worst[f"difference_tplus{h}_percentage_points"]), 6),
            "forward_price_jump_8pct_flag": (
                events_by_key[(worst["stock_id"], worst["event_day"])]
                ["forward_price_jump_8pct_flag"] == "True"
                or worst["control_forward_jump8_flag"] == "True"
            ),
        } if worst else None,
        "not_statistical_confidence_interval_or_pit_strategy": True,
    }


def compute(archive_blob):
    original, events, pairs = archive(archive_blob)
    by_key = {(e["stock_id"], e["event_day"]): e for e in events}
    buckets = {}
    for gap in GAPS:
        kept = cluster_keep(events, gap)
        for group in GROUPS:
            matches = [
                p for p in pairs
                if p["group"] == group and p["match_status"] == "MATCHED"
                and (p["stock_id"], p["event_day"]) in kept
            ]
            for h in HORIZONS:
                groupkey = f"gap{gap}|{group}|tplus{h}"
                cell = summarize_group(matches, by_key, h)
                if (cell["matched_pairs"]
                    != original["summary"]["groups"][f"gap{gap}|{group}"]
                    [f"tplus{h}"]["paired_n"]):
                    raise ValueError("Source matched denominator changed under cluster gap")
                expected = original["summary"]["groups"][f"gap{gap}|{group}"][f"tplus{h}"]["difference_event_minus_control_pp"]
                if (expected is None) != (cell["original_mean_event_minus_control_pp"] is None):
                    raise ValueError("Archived matched mean missing unexpectedly")
                if expected is not None and abs(expected - cell["original_mean_event_minus_control_pp"]) > .000002:
                    raise ValueError("Original mean pair difference was modified")
                buckets[groupkey] = cell
    report = {
        "schema_version": 1, "state": STATE,
        "input_run": PARENT_RUN, "input_artifact": PARENT_ARTIFACT,
        "input_zip_sha256": ZIP_SHA,
        "original_source_pinned_and_derived_ledger_verified": True,
        "no_new_market_data_requested": True,
        "analysis_plan_timing": "POSTHOC_DESCRIPTIVE_OUTLIER_AND_INFLUENCE_AUDIT",
        "forward_8pct_jump_flag_is_outcome_QA_not_trading_filter": True,
        "discontinuity_may_be_real_price_move_not_proof_of_corporate_action": True,
        "10pct_trim_and_leave_one_code_are_exploratory_sensitivity_not_model_selection": True,
        "no_small_sample_p_value_or_ci_claims": True,
        "group_overlap_and_nonrandom_control_selection_unresolved": True,
        "source_16_codes_not_true_complete_historic_twse_tpex_issuer_day_universe": True,
        "source_16_code_provider_rights": "FINMIND_FREE_PRIVATE_NONCOMMERCIAL_ONLY",
        "original_events_n": len(events),
        "matched_pairs_gap10_all_events": original["summary"]["groups"]["gap10|ALL_EVENTS"]["matched_pairs"],
        "sensitivities": buckets,
        **{k: False for k in BLOCKED},
    }
    return {
        "robustness_manifest.json": canonical_json(report),
        "quality_gate.json": canonical_json({
            "status": "STOP_REVIEW_REQUIRED", "errors": [],
            "source_archive_sha256_verified": True,
            "independent_pair_difference_replay_verified": True,
            "full_market_investable_pnl_verified": False,
            "pattern_strategy_ranking_authorized": False,
        }),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    expected = compute(a.input.read_bytes())
    if a.verify:
        for name, blob in expected.items():
            f = a.out / name
            if f.is_symlink() or not f.is_file() or f.read_bytes() != blob:
                raise ValueError("Independent rerun of robustness report differs: " + name)
    else:
        a.out.mkdir(parents=True, exist_ok=False)
        for name, blob in expected.items():
            (a.out / name).write_bytes(blob)
    summary = json.loads(expected["robustness_manifest.json"])
    for key in ("gap10|ALL_EVENTS|tplus3", "gap10|ALL_EVENTS|tplus5",
                "gap10|bullish_fvg|tplus5"):
        cell = summary["sensitivities"][key]
        print(json.dumps({
            "group": key, "matched": cell["matched_pairs"],
            "unflagged": cell["unflagged_sensitivity_pairs"],
            "raw_difference_pp": cell["original_mean_event_minus_control_pp"],
            "unflagged_difference_pp": cell["unflagged_mean_difference_pp"],
            "largest_abs_pair": cell["most_influential_absolute_pair"],
            "quality": "STOP_REVIEW_REQUIRED",
        }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
