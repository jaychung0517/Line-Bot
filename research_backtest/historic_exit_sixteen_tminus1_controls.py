"""Archived 16 historic exit-code REAL T-1 pattern and matched NONspike audit.

Offline/private/noncommercial only. Freeze and SHA-validate both previous
archives, reparse original provider OHLCV, preserve signal denominators,
use seven existing T-1 definitions, and never rank/tune on future returns.

Matched controls and cluster gaps are exploratory descriptive robustness,
not PIT issuer evidence, adjusted total returns, executable PnL, or a
TWSE+TPEx all-market historical strategy.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import io
import json
import math
import statistics
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from research_backtest.phase1 import BAR_FIELDS, EVENT_FIELDS, event_rows, normalize_bars
from research_backtest.real_three_stock_event_study import classify_pre_volume, PATTERNS
from research_backtest.diverse_eight_qa_pattern_replay import valid_provider_record
from research_backtest.historic_exit_sixteen_price_coverage import (
    verify as verify_original, verified_cohort_zip, canonical_source,
    COHORT_ARCHIVE_SHA, MIN_WARMUP, SOURCE_STATE, UNVERIFIED, canonical_json, digest,
)

PRICE_SOURCE_ZIP_SHA256 = "5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
PRICE_SOURCE_RUN = 43205148964
PRICE_SOURCE_ARTIFACT = 13937221202
MAX_PRICE_ZIP = 20_000_000
SIGNALS = 2232
RAW_BARS = 26580
VALID_BARS = 26363
CODES = 16
HORIZONS = (1, 3, 5, 10)
GAPS = (0, 5, 10, 20)
MATCH_DAYS = 63                    # observed same-code bars, not calendar days
EMBARGO = 10                       # observed code bars from ANY 2x red-K day
RAW_PRE = 252
RAW_FWD = 10
GROUPS = ("ALL_EVENTS",) + PATTERNS
STATE = "FROZEN_16_HISTORIC_CODES_SEVEN_TMINUS1_PATTERNS_MATCHED_CONTROLS_EXPLORATORY"
LIMITS = (
    "ordinary_share_and_issuer_pit_verified", "true_twse_tpex_issuer_day_universe",
    "historic_exchange_session_and_halts_verified",
    "complete_corporate_actions_adjusted",
    "actual_market_fill_and_cost_net_pnl_verified",
    "oos_causal_volume_effect_verified",
    "production_strategy_deployment_authorized",
)
COLUMNS = (
    "stock_id", "retrospective_exit_date", "source_alignment",
    "event_day", "event_year", "t_index", "pre_features_asof",
    "volume_class", "raw_pre252_invalid", "raw_forward10_invalid",
    "forward10_observed", "source_qa_pass", "strict_forward_source_qa_pass",
    "forward_price_jump_8pct_flag", *PATTERNS,
    *(f"event_tplus{h}_gross" for h in HORIZONS),
)
PAIR_COLUMNS = (
    "group", "stock_id", "event_day", "t_index", "event_qa",
    "match_status", "control_day", "control_t_index", "control_forward_jump8_flag",
    *(f"event_tplus{h}_gross" for h in HORIZONS),
    *(f"control_tplus{h}_gross" for h in HORIZONS),
    *(f"difference_tplus{h}_percentage_points" for h in HORIZONS),
)


def csv_encode(fields, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n",
                            extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: "" if row.get(k) is None else row.get(k, "") for k in fields})
    return buffer.getvalue().encode("utf-8")


def load_csv(blob):
    return list(csv.DictReader(io.StringIO(blob.decode("utf-8"), newline="")))


def quality_at(raw_idx, bad_sorted, forward_complete):
    pre_idx = bisect.bisect_left(bad_sorted, raw_idx - RAW_PRE)
    post_idx = bisect.bisect_right(bad_sorted, raw_idx)
    pre_bad = pre_idx < len(bad_sorted) and bad_sorted[pre_idx] <= raw_idx
    post_bad = post_idx < len(bad_sorted) and bad_sorted[post_idx] <= raw_idx + RAW_FWD
    return {
        "raw_pre252_invalid": bool(pre_bad),
        "raw_forward10_invalid": bool(post_bad),
        "forward10_observed": bool(forward_complete),
        "source_qa_pass": not (pre_bad or post_bad),
        "strict_forward_source_qa_pass": not (pre_bad or post_bad) and forward_complete,
    }


def forward_returns(bars, idx):
    return {
        h: bars[idx + h]["close"] / bars[idx + 1]["open"] - 1
        if idx + h < len(bars) else None
        for h in HORIZONS
    }


def price_jump_flag(bars, idx):
    """Ex-post unadjusted discontinuity WARNING ONLY, never a trading feature."""
    if idx + RAW_FWD >= len(bars):
        return None
    for j in range(idx + 1, idx + RAW_FWD + 1):
        previous = bars[j - 1]["close"]
        if (abs(bars[j]["open"] / previous - 1) >= .08
            or abs(bars[j]["close"] / previous - 1) >= .08):
            return True
    return False


def analyze_symbol(code, exit_day, alignment, original_rows, bars, source_events):
    """Pure study of independently-supplied source-verified bars and events.

    Ex-post raw QA is for DESCRIPTIVE population, not for a T-close signal.
    """
    raw_index = {}
    for i, r in enumerate(original_rows):
        date = str(r.get("date", ""))
        if date in raw_index:
            raise ValueError("Ambiguous duplicated original raw date")
        raw_index[date] = i
    bar_index = {r["date"]: i for i, r in enumerate(bars)}
    if len(bar_index) != len(bars):
        raise ValueError("Duplicated normalized date")
    bad = sorted(i for i, r in enumerate(original_rows) if not valid_provider_record(r))
    if len(original_rows) - len(bars) != len(bad):
        raise ValueError("Unexpected provider normalization loss vs raw invalid rows")
    event_ids = set()
    for e in source_events:
        d = e["date"]
        if d not in bar_index or int(bar_index[d]) < MIN_WARMUP:
            raise ValueError("Archived signal absent from valid 500-bar source history")
        if d in event_ids:
            raise ValueError("Duplicate archived signal day")
        event_ids.add(d)
    # Check the original T-close red+2x event set against strictly historical V1/V5/V60.
    expected = event_rows(bars, min_history=MIN_WARMUP, action_dates=None)
    if [(e["date"], e["matched"]) for e in expected] != [
        (e["date"], e["matched"]) for e in source_events
    ]:
        raise ValueError("Original signal recomputation differs; prevent contaminated control")
    if any(bars[i]["stock_id"] != code for i in range(len(bars))):
        raise ValueError("Cross-symbol provider data")
    spikes = {bar_index[d] for d in event_ids}
    signal_records = []
    for e in source_events:
        i = bar_index[e["date"]]
        raw_i = raw_index.get(e["date"])
        if raw_i is None:
            raise ValueError("Normalized signal lacks original raw date")
        q = quality_at(raw_i, bad, i + RAW_FWD < len(bars))
        features = classify_pre_volume(bars[:i])  # ONLY T-1 features
        ret = forward_returns(bars, i)
        record = {
            "stock_id": code,
            "retrospective_exit_date": exit_day,
            "source_alignment": alignment,
            "event_day": e["date"],
            "event_year": e["date"][:4],
            "t_index": i,
            "pre_features_asof": bars[i - 1]["date"],
            "volume_class": e["matched"],
            **q, **features,
            "forward_price_jump_8pct_flag": price_jump_flag(bars, i),
            **{f"event_tplus{h}_gross": ret[h] for h in HORIZONS},
        }
        signal_records.append(record)

    # Control pool is strictly a red-K NONspike on same code. NEVER reuse spike
    # as control. Embargo near ALL ORIGINAL signals, not only QA-passing spikes.
    controls = []
    for i in range(MIN_WARMUP, len(bars) - RAW_FWD):
        b = bars[i]
        if b["close"] <= b["open"] or i in spikes:
            continue
        if any(abs(i - x) <= EMBARGO for x in spikes):
            continue
        raw_i = raw_index.get(b["date"])
        if raw_i is None:
            raise ValueError("Normalized control lacks original raw date")
        if not quality_at(raw_i, bad, True)["strict_forward_source_qa_pass"]:
            continue
        v = b["volume_shares"]
        prior = bars[:i]
        bases = (prior[-1]["volume_shares"],
                 sum(x["volume_shares"] for x in prior[-5:]) / 5,
                 sum(x["volume_shares"] for x in prior[-60:]) / 60)
        if any(v >= 2 * baseline for baseline in bases if baseline > 0):
            raise ValueError("Unrecognized red-volume day offered as NONspike control")
        controls.append({
            "stock_id": code, "t_index": i, "day": b["date"],
            "year": b["date"][:4],
            "features": classify_pre_volume(prior),
            "gross": forward_returns(bars, i),
            "jump8": price_jump_flag(bars, i),
        })
    return signal_records, controls


def match_group(group, events, controls):
    """Greedy nearest same-code, same-year, same-pattern nonspike control.

    Controls are not reused WITHIN each group. Cross-group reuse is allowed and
    explicitly reported; groups overlap, not independent hypothesis tests.
    """
    pool = {}
    for c in controls:
        pool.setdefault(c["stock_id"], []).append(c)
    used = set()
    pairs = []
    for e in sorted(events, key=lambda z: (z["stock_id"], z["event_day"])):
        if group != "ALL_EVENTS" and not e[group]:
            continue
        status = ("SOURCE_QA_EXCLUDED" if not e["source_qa_pass"]
                  else "FORWARD_CENSORED_OR_INVALID" if not e["strict_forward_source_qa_pass"]
                  else "NO_VALID_CONTROL")
        chosen = None
        if status == "NO_VALID_CONTROL":
            candidates = [
                c for c in pool.get(e["stock_id"], [])
                if c["year"] == e["event_year"]
                and abs(c["t_index"] - e["t_index"]) <= MATCH_DAYS
                and (c["stock_id"], c["t_index"]) not in used
                and (group == "ALL_EVENTS" or c["features"][group])
            ]
            if candidates:
                chosen = min(candidates, key=lambda c: (
                    abs(c["t_index"] - e["t_index"]), c["t_index"]
                ))
                used.add((chosen["stock_id"], chosen["t_index"]))
                status = "MATCHED"
        entry = {
            "group": group, "stock_id": e["stock_id"],
            "event_day": e["event_day"], "t_index": e["t_index"],
            "event_qa": bool(e["strict_forward_source_qa_pass"]),
            "match_status": status,
            "control_day": chosen["day"] if chosen else "",
            "control_t_index": chosen["t_index"] if chosen else None,
            "control_forward_jump8_flag": chosen["jump8"] if chosen else None,
        }
        for h in HORIZONS:
            ev = e[f"event_tplus{h}_gross"]
            cv = chosen["gross"][h] if chosen else None
            entry[f"event_tplus{h}_gross"] = ev
            entry[f"control_tplus{h}_gross"] = cv
            entry[f"difference_tplus{h}_percentage_points"] = (
                100 * (ev - cv) if ev is not None and cv is not None else None
            )
        pairs.append(entry)
    return pairs


def cluster_keep(events, gap):
    keep = set()
    last = {}
    # The cluster key must use ALL original events, not outcome/QA/pattern ranks.
    for e in sorted(events, key=lambda x: (x["stock_id"], x["t_index"])):
        code, idx = e["stock_id"], e["t_index"]
        if code not in last or idx - last[code] > gap:
            keep.add((code, e["event_day"]))
            last[code] = idx
    return keep


def report(event_rows, pair_rows, counts):
    groups = {}
    for gap in GAPS:
        keep = cluster_keep(event_rows, gap)
        for group in GROUPS:
            rows = [r for r in pair_rows if r["group"] == group
                    and (r["stock_id"], r["event_day"]) in keep]
            states = Counter(r["match_status"] for r in rows)
            pairs = [r for r in rows if r["match_status"] == "MATCHED"]
            stats = {
                "gap_in_observed_stock_bars": gap,
                "original_signals_count": len(rows),
                "source_qa_excluded": states["SOURCE_QA_EXCLUDED"],
                "forward_censored_or_invalid": states["FORWARD_CENSORED_OR_INVALID"],
                "strict_source_qa_count": states["NO_VALID_CONTROL"] + states["MATCHED"],
                "matched_pairs": len(pairs),
                "no_valid_matching_nonspike_control": states["NO_VALID_CONTROL"],
                "paired_unique_symbols": len({x["stock_id"] for x in pairs}),
                "matched_ticker_counts": dict(sorted(Counter(x["stock_id"] for x in pairs).items())),
                "pair_flags_8pct_control": sum(x["control_forward_jump8_flag"] is True for x in pairs),
            }
            if len(rows) != sum(states.values()):
                raise ValueError("Status denominator mismatch")
            for h in HORIZONS:
                valid = [r for r in pairs if r[f"difference_tplus{h}_percentage_points"] is not None]
                def mean_key(key, scale=1):
                    return round(scale * statistics.mean(x[key] for x in valid), 6) if valid else None
                stats[f"tplus{h}"] = {
                    "paired_n": len(valid),
                    "event_gross_mean_pct": mean_key(f"event_tplus{h}_gross", 100),
                    "control_gross_mean_pct": mean_key(f"control_tplus{h}_gross", 100),
                    "difference_event_minus_control_pp": mean_key(
                        f"difference_tplus{h}_percentage_points"),
                    "difference_median_pp": round(statistics.median(
                        x[f"difference_tplus{h}_percentage_points"] for x in valid
                    ), 6) if valid else None,
                }
            groups[f"gap{gap}|{group}"] = stats
    return {
        "source_symbols_frozen": counts["codes"],
        "original_events": counts["events"],
        "archived_valid_ohlcv_bars": counts["bars"],
        "source_strict_qa_events": sum(x["strict_forward_source_qa_pass"] for x in event_rows),
        "source_qa_excluded": sum(not x["source_qa_pass"] for x in event_rows),
        "forward_censored_or_invalid": sum(
            x["source_qa_pass"] and not x["strict_forward_source_qa_pass"] for x in event_rows
        ),
        "source_events_forward8pct_jumps": sum(x["forward_price_jump_8pct_flag"] is True
                                              for x in event_rows),
        "per_symbol_event_count": dict(sorted(Counter(x["stock_id"] for x in event_rows).items())),
        "pattern_overlap_not_independent": True,
        "cluster_rule_frozen_before_matched_outcomes": True,
        "controls_derive_only_from_nonspike_red_t_days": True,
        "matched_by_historical_symbol_year_and_nearest_63_observed_bars": True,
        "controls_embargoed_10_bars_from_any_original_spike": True,
        "pairs_not_rematched_under_cluster_sensitivity": True,
        "source_qa_uses_forward_bars_expost_not_a_trade_feature": True,
        "groups": groups,
    }


def unpack_pinned_price_archive(zip_blob, root):
    if not zip_blob or len(zip_blob) > MAX_PRICE_ZIP or digest(zip_blob) != PRICE_SOURCE_ZIP_SHA256:
        raise ValueError("16-code original price ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(zip_blob)) as z:
        names = z.namelist()
        if (len(names) > 100 or len(names) != len(set(names))
            or any(
                n.startswith("/") or ".." in Path(n).parts
                or not (n.startswith(("private_provider/", "normalized/", "derived_events/"))
                        or n in {"manifest.json", "quality_gate.json", "frozen_cohort.json"})
                for n in names
            )):
            raise ValueError("Unexpected/unsafe original source archive member")
        for info in z.infolist():
            if info.is_dir() or ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError("Unsafe ZIP archive directory or symlink")
            if info.file_size > 8_000_000:
                raise ValueError("Unexpected oversized member")
        for n in names:
            file = root / n
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(z.read(n))  # CRC checked; never unverified path extract
    return names


def replay(source_root, cohort_blob):
    cohort, cohort_proof = verified_cohort_zip(cohort_blob)
    gate = verify_original(source_root, cohort_blob)
    if gate.get("status") != "STOP_REVIEW_REQUIRED" or gate.get("errors") != []:
        raise ValueError("Previous original provider source failed independent full replay")
    source = json.loads((source_root / "manifest.json").read_bytes())
    if (source.get("state") != SOURCE_STATE
        or source.get("summary", {}).get("episodes_reported") != CODES
        or source.get("summary", {}).get("valid_price_bars") != VALID_BARS
        or source.get("summary", {}).get("total_source_rows") != RAW_BARS
        or source.get("summary", {}).get("red_2x_signal_days_after_500_bars") != SIGNALS
        or source.get("summary", {}).get("with_prior_500_observed_bars") != 15
        or any(source.get(k) is not False for k in UNVERIFIED)):
        raise ValueError("Wrong archived 16-code source counts or permissions")

    events = []
    controls = []
    status = Counter()
    for plan, item in zip(cohort, source["quality"]):
        code = plan["stock_id"]
        exit_day = plan["retrospective_exit_date"]
        for k, v in (("stock_id", code), ("retrospective_exit_date", exit_day),
                     ("source_alignment", plan["source_alignment"]),
                     ("request_start", plan["request_start"]), ("request_end", plan["request_end"])):
            if item.get(k) != v:
                raise ValueError("Original provider episode order/stratum tampered: " + code)
        status[item["status"]] += 1
        src = item.get("provider_source")
        if not src:
            raise ValueError("One of fixed 16 code/episode sources disappeared")
        blob = (source_root / src["path"]).read_bytes()
        if digest(blob) != src["sha256"] or len(blob) != src["bytes"]:
            raise ValueError("Original response SHA lost at analysis stage")
        raw = json.loads(blob)
        if canonical_source(raw) != blob:
            raise ValueError("Provider raw JSON not original canonical source")
        bar_file = item.get("normalized_price")
        bars = []
        if bar_file:
            rows = load_csv((source_root / bar_file["path"]).read_bytes())
            bars = [{**r, **{k: float(r[k]) for k in BAR_FIELDS
                             if k not in ("date", "stock_id")}} for r in rows]
        saved_events = item.get("derived_events")
        events_for_symbol = []
        if saved_events:
            events_for_symbol = load_csv((source_root / saved_events["path"]).read_bytes())
        per_events, per_controls = analyze_symbol(code, exit_day,
                                                   plan["source_alignment"],
                                                   raw, bars, events_for_symbol)
        if len(per_events) != item["events_red_2x_after_500_bars"]:
            raise ValueError("Signal count differs from archived source")
        events.extend(per_events)
        controls.extend(per_controls)
    if len(events) != SIGNALS or sum(x["valid_bars"] for x in source["quality"]) != VALID_BARS:
        raise ValueError("16-episode complete event denominators differ")
    pairs = []
    for group in GROUPS:
        pairs.extend(match_group(group, events, controls))
    counts = {"codes": len(cohort), "events": len(events), "bars": VALID_BARS}
    summary = report(events, pairs, counts)
    manifest = {
        "schema_version": 1, "state": STATE,
        "source_run": PRICE_SOURCE_RUN,
        "source_artifact": PRICE_SOURCE_ARTIFACT,
        "source_zip_sha256": PRICE_SOURCE_ZIP_SHA256,
        "original_cohort_zip_sha256": COHORT_ARCHIVE_SHA,
        "original_cohort_proof": cohort_proof,
        "original_source_gate_replayed": True,
        "source_code_quality_states": dict(sorted(status.items())),
        "pre_T_features_asof": "T-1", "event_definition": "T_close red K and volume>=2x prior V1/V5/V60",
        "zero_new_provider_calls": True,
        "controls_are_expost_descriptive_and_not_exchange_verified": True,
        "outcomes": "unfilled, unadjusted T+1 open to T+H close; gross only",
        "finmind_free_private_noncommercial_only": True,
        "source_data_not_redistributed": True,
        "gross_statistics_not_trade_recommendations": True,
        "summary": summary,
        **{k: False for k in LIMITS},
    }
    return manifest, events, pairs


def expected_artifacts(source_blob, cohort_blob, work_root):
    work_root.mkdir(parents=True, exist_ok=False)
    unpack_pinned_price_archive(source_blob, work_root)
    try:
        manifest, events, pairs = replay(work_root, cohort_blob)
    finally:
        # This analysis never publishes raw provider data in newly derived outputs.
        pass
    ev = csv_encode(COLUMNS, events)
    pair = csv_encode(PAIR_COLUMNS, pairs)
    manifest["event_ledger_sha256"] = digest(ev)
    manifest["event_ledger_bytes"] = len(ev)
    manifest["pair_ledger_sha256"] = digest(pair)
    manifest["pair_ledger_bytes"] = len(pair)
    gate = {
        "status": "STOP_REVIEW_REQUIRED", "errors": [],
        "original_archived_source_replayed": True,
        "all_seven_patterns_asof_tminus1": True,
        "matched_controls_only_exploratory": True,
        "historical_issuer_pit_verified": False,
        "executable_adjusted_profit_verified": False,
        "full_market_backtest_complete": False,
    }
    return {
        "event_tminus1_patterns.csv": ev,
        "matched_nonspike_control_pairs.csv": pair,
        "manifest.json": canonical_json(manifest),
        "quality_gate.json": canonical_json(gate),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-zip", type=Path, required=True)
    ap.add_argument("--cohort-zip", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="tw-volume-offline-16-") as directory:
        output = expected_artifacts(
            args.source_zip.read_bytes(), args.cohort_zip.read_bytes(),
            Path(directory) / "original-source"
        )
    if args.verify:
        for name, content in output.items():
            f = args.out / name
            if f.is_symlink() or not f.is_file() or f.read_bytes() != content:
                raise ValueError("Recomputed historic T-1 source/pair report differs: " + name)
    else:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, content in output.items():
            (args.out / name).write_bytes(content)
    result = json.loads(output["manifest.json"])
    s = result["summary"]
    print(json.dumps({
        "state": result["state"],
        "original_events": s["original_events"],
        "strict_source_qa_events": s["source_strict_qa_events"],
        "groups_gap10": {g: s["groups"][f"gap10|{g}"]["matched_pairs"] for g in GROUPS},
        "verification": args.verify, "quality_status": "STOP_REVIEW_REQUIRED",
    }, sort_keys=True))


if __name__ == "__main__":
    main()
