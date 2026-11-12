"""Synthetic-only invariants; no network, provider accounts or historical PnL claims."""
import datetime as dt

import pytest

from research_backtest.phase1 import event_rows, normalize_bars
from research_backtest.historic_exit_sixteen_tminus1_controls import (
    HORIZONS, GROUPS, PATTERNS, quality_at, analyze_symbol, match_group,
    cluster_keep, report, unpack_pinned_price_archive, csv_encode,
    COLUMNS, PAIR_COLUMNS
)


def source_bars(spikes=(540, 543), length=620):
    raw = []
    for i in range(length):
        vol = 10_000 if i in spikes else 1_000
        raw.append({
            "date": (dt.date(2019, 1, 1) + dt.timedelta(days=i)).isoformat(),
            "stock_id": "4888",
            "open": 10, "max": 11, "min": 9.5, "close": 10.5,
            "Trading_Volume": vol, "Trading_money": 10 * vol
        })
    bars, rejected = normalize_bars(raw, "4888")
    assert not rejected
    return raw, bars, event_rows(bars, min_history=500, action_dates=None)


def test_raw_invalid_lookback_forward_and_right_censor_qa():
    assert quality_at(700, [], True)["strict_forward_source_qa_pass"] is True
    assert quality_at(700, [450], True)["raw_pre252_invalid"] is True
    assert quality_at(700, [710], True)["raw_forward10_invalid"] is True
    assert quality_at(700, [711], True)["strict_forward_source_qa_pass"] is True
    assert quality_at(700, [], False)["strict_forward_source_qa_pass"] is False


def test_true_tminus1_patterns_and_all_original_signal_denominator():
    raw, bars, volume_events = source_bars()
    assert len(volume_events) == 2
    event, controls = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                                     raw, bars, volume_events)
    assert len(event) == 2
    assert event[0]["event_day"] == bars[540]["date"]
    assert event[0]["pre_features_asof"] == bars[539]["date"]
    assert all(set(PATTERNS).issubset(e.keys()) for e in event)
    assert all(e["source_qa_pass"] for e in event)
    assert all(e["forward_price_jump_8pct_flag"] is False for e in event)
    assert all(c["t_index"] not in {540, 543} for c in controls)
    assert all(abs(c["t_index"] - s) > 10 for c in controls for s in (540, 543))
    assert all(c["gross"][10] is not None for c in controls)


def test_cluster_dedup_uses_first_signal_never_future_outcome():
    raw, bars, volume_events = source_bars()
    events, controls = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                                     raw, bars, volume_events)
    assert len(cluster_keep(events, 0)) == 2
    assert len(cluster_keep(events, 5)) == 1
    assert len(cluster_keep(events, 10)) == 1
    changed = [{**e, "event_tplus3_gross": 100.0} for e in events]
    assert cluster_keep(events, 5) == cluster_keep(changed, 5)
    assert len(controls) > 0


def test_same_code_same_year_nearest_nonspike_and_no_within_group_reuse():
    raw, bars, volume_events = source_bars()
    events, controls = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                                     raw, bars, volume_events)
    pairs = match_group("ALL_EVENTS", events, controls)
    assert len(pairs) == 2
    assert all(p["match_status"] == "MATCHED" for p in pairs)
    assert len({p["control_t_index"] for p in pairs}) == 2
    assert all(abs(p["t_index"] - p["control_t_index"]) <= 63 for p in pairs)
    assert all(bars[p["control_t_index"]]["date"][:4] == p["event_day"][:4] for p in pairs)
    # One matched control can be reused across overlapping patterns, but never
    # within the same group; all event and reason counts remain explicit.
    summary = report(events, pairs, {"codes": 1, "events": 2, "bars": len(bars)})
    assert summary["groups"]["gap0|ALL_EVENTS"]["matched_pairs"] == 2
    assert summary["groups"]["gap5|ALL_EVENTS"]["matched_pairs"] == 1
    assert summary["groups"]["gap5|ALL_EVENTS"]["tplus3"]["paired_n"] == 1


def test_empty_pattern_has_zero_pairs_not_exaggerated_failure():
    raw, bars, volume_events = source_bars()
    events, controls = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                                     raw, bars, volume_events)
    for e in events:
        e["bullish_fvg"] = False
    rows = match_group("bullish_fvg", events, controls)
    assert rows == []
    assert len(match_group("ALL_EVENTS", events, controls)) == 2


def test_source_quality_rejection_keeps_all_signal_denominators():
    raw, bars, volume_events = source_bars()
    raw[530]["max"] = 0  # synthetic later corruption inside T-252, source QA only
    with pytest.raises(ValueError, match="normalization loss"):
        analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                       raw, bars, volume_events)
    # Preserve original raw+bar alignment with separately prefiltered source
    # instead of silently imputing invalid OHLCV as zero.
    clean_bars, bad = normalize_bars(raw, "4888")
    assert bad["invalid_ohlcv"] == 1
    recomputed = event_rows(clean_bars, min_history=500, action_dates=None)
    events, controls = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                                     raw, clean_bars, recomputed)
    assert len(events) == 2
    assert all(e["raw_pre252_invalid"] for e in events)
    pairs = match_group("ALL_EVENTS", events, controls)
    assert all(p["match_status"] == "SOURCE_QA_EXCLUDED" for p in pairs)
    assert len(pairs) == len(events)


def test_future_prices_do_not_modify_tminus1_flags():
    raw, bars, ev = source_bars()
    source, _ = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE", raw, bars, ev)
    other = [dict(x) for x in raw]
    for i in range(551, len(other)):
        other[i]["open"] *= 4
        other[i]["close"] *= 4
        other[i]["max"] *= 4
        other[i]["min"] *= 4
    revised_bars, errors = normalize_bars(other, "4888")
    assert not errors
    # T=540 is the earliest spike and T-1 flags cannot change when only
    # data after T+10 changes.
    changed, _ = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                                other, revised_bars, ev)
    assert {k: source[0][k] for k in PATTERNS} == {k: changed[0][k] for k in PATTERNS}


def test_output_is_byte_deterministic_and_censored_missing_returns_explicit():
    raw, bars, ev = source_bars(spikes=(610,), length=615)
    events, controls = analyze_symbol("4888", "2021-01-01", "BOTH_DATE_AGREE",
                                     raw, bars, ev)
    assert len(events) == 1
    assert events[0]["source_qa_pass"] is True
    assert events[0]["forward10_observed"] is False
    assert events[0]["event_tplus10_gross"] is None
    pairs = match_group("ALL_EVENTS", events, controls)
    assert pairs[0]["match_status"] == "FORWARD_CENSORED_OR_INVALID"
    assert csv_encode(COLUMNS, events) == csv_encode(COLUMNS, events)
    assert csv_encode(PAIR_COLUMNS, pairs) == csv_encode(PAIR_COLUMNS, pairs)


def test_source_pin_denies_missing_or_fake_zip_before_parse(tmp_path):
    with pytest.raises(ValueError, match="ZIP SHA256"):
        unpack_pinned_price_archive(b"fake zip", tmp_path)
