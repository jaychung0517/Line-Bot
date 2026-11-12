"""Synthetic-only audit regressions, no live provider access or ROI fitting."""
import json
from pathlib import Path

import pytest

from research_backtest.historic_sixteen_outlier_robustness import (
    archive, avg, loo_range, summarize_group, trimmed_10pct, compute, ZIP_SHA
)


def match(code, day, h3, h5, event_jump="False", ctrl_jump="False"):
    p = {
        "group": "bullish_fvg", "stock_id": code, "event_day": day,
        "match_status": "MATCHED", "control_forward_jump8_flag": ctrl_jump,
    }
    for h in (1, 3, 5, 10):
        d = h3 if h == 3 else h5 if h == 5 else 0
        p[f"difference_tplus{h}_percentage_points"] = str(d)
    e = {"stock_id": code, "event_day": day,
         "forward_price_jump_8pct_flag": event_jump}
    return p, e


def test_mean_and_trim_sensitivity_not_available_for_small_n():
    assert avg([]) is None
    assert avg([1, 3]) == 2.0
    assert trimmed_10pct([2, 4]) is None
    assert trimmed_10pct(list(range(20))) == 9.5
    assert loo_range([], 3, "ticker") is None


def test_extreme_8pct_flag_can_reverses_small_group_5day_mean():
    pairs = []
    events = {}
    for i in range(8):
        p, e = match(str(3000+i), f"2020-07-{i+1:02d}", -1, -1)
        pairs.append(p)
        events[(p["stock_id"], p["event_day"])] = e
    p, e = match("4725", "2020-07-03", 8, 151.34552, event_jump="True")
    pairs.append(p)
    events[(p["stock_id"], p["event_day"])] = e
    x = summarize_group(pairs, events, 5)
    assert x["matched_pairs"] == 9
    assert x["unflagged_sensitivity_pairs"] == 8
    assert x["pairs_8pct_flagged_either_forward10_leg"] == 1
    assert x["original_mean_event_minus_control_pp"] > 15
    assert x["unflagged_mean_difference_pp"] == -1
    assert x["most_influential_absolute_pair"]["stock_id"] == "4725"
    assert x["most_influential_absolute_pair"]["forward_price_jump_8pct_flag"] is True


def test_both_control_and_event_forward_jump_flags_are_descriptive_only():
    p1, e1 = match("1111", "2020-01-05", 3, 5, "False", "True")
    p2, e2 = match("2222", "2020-01-08", 0, 0, "False", "False")
    p3, e3 = match("3333", "2020-01-10", -3, -5, "True", "False")
    pairs = [p1, p2, p3]
    e = {(x["stock_id"], x["event_day"]): y for x, y in ((p1,e1),(p2,e2),(p3,e3))}
    x = summarize_group(pairs, e, 3)
    assert x["matched_pairs"] == 3
    assert x["unflagged_sensitivity_pairs"] == 1
    assert x["unflagged_mean_difference_pp"] == 0
    assert x["original_mean_event_minus_control_pp"] == 0


def test_loo_code_not_fake_confidence_intervals():
    p = []
    ev = {}
    for i in range(24):
        item, row = match(str(1100+i%4), f"2020-02-{i+1:02d}", i, i)
        p.append(item)
        ev[(item["stock_id"], item["event_day"])] = row
    x = summarize_group(p, ev, 3)
    assert x["original_leave_one_ticker_out_pp"]["n_removed_groups"] == 4
    assert x["unflagged_leave_one_ticker_year_out_pp"] is None or (
        "n_removed_groups" in x["unflagged_leave_one_ticker_year_out_pp"]
    )
    assert x["original_trimmed_10pct_pp"] is not None


def test_pinned_source_zip_cannot_be_substituted_with_synthetic():
    with pytest.raises(ValueError, match="ZIP SHA256"):
        archive(b"fake")
    with pytest.raises(ValueError, match="ZIP SHA256"):
        compute(b"fake")
    assert len(ZIP_SHA) == 64
