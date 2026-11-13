"""No-network source-row T+1/3/5 gross QA: never infer executable strategy PnL."""
import copy
import json
import pytest

from research_backtest import fugle_one_stock_free_api_pilot as source
from research_backtest import fugle_one_stock_forward_response as m


def test_original_2x_red_K_signal_and_unmatched_red_controls():
    rows = source.fake_response()["data"]
    out = m.source_row_forward_preview(rows)
    assert out["original_source_bar_count"] == 90
    assert out["prior_60_bar_warmup_excluded"] == 60
    assert out["signal_candidate_n"] == 1
    assert out["unmatched_same_ticker_red_nonspike_comparison_n"] == 29
    assert out["real_net_pnl_or_trade_win_rate_estimated"] is False
    assert out["source_row_calendar_not_official_venue_verified"] is True
    for h in ("T+1", "T+3", "T+5"):
        sig = out["horizons_in_source_rows_only"][h]["red_2x"]
        assert sig["all_candidate_dates"] == 1
        assert sig["future_price_observable"] == 1
        assert sig["right_censored_unpriced"] == 0
        assert sig["gross_Tclose_to_TplusHclose_mean_percent"] == 0.0
        assert sig["gross_next_open_to_TplusHclose_mean_percent"] == 1.0
        assert sig["Tclose_to_future_close_positive_n"] == 0
        assert sig["next_open_to_future_close_positive_n"] == 1
    m.verify_no_trade_promotion(out, counted_signals=1, priced_rows=90)


def test_tail_signal_retained_and_right_censored_not_silent_drop():
    rows = copy.deepcopy(source.fake_response()["data"])
    rows[-1]["volume"] = 7000
    out = m.source_row_forward_preview(rows)
    assert out["signal_candidate_n"] == 2
    for h in ("T+1", "T+3", "T+5"):
        z = out["horizons_in_source_rows_only"][h]["red_2x"]
        assert z["all_candidate_dates"] == 2
        assert z["right_censored_unpriced"] == 1
        assert z["future_price_observable"] == 1
    assert out["adjacent_signal_T_gap_lte_5_source_rows_pairs"] == 0


def test_multiple_adjacent_signal_pairs_explicitly_counted():
    rows = copy.deepcopy(source.fake_response()["data"])
    rows[64]["volume"] = 8000
    out = m.source_row_forward_preview(rows)
    assert out["signal_candidate_n"] == 2
    assert out["adjacent_signal_T_gap_lte_5_source_rows_pairs"] == 1


def test_gap_over_three_percent_is_reported_but_not_fill_assumption():
    rows = copy.deepcopy(source.fake_response()["data"])
    rows[63].update(open=108.0, high=110.0, low=99.0, close=101.0)
    out = m.source_row_forward_preview(rows)
    item = out["horizons_in_source_rows_only"]["T+1"]["red_2x"]
    assert item["gap_over_plus3_percent_next_open_n"] == 1
    assert item["gross_Tclose_to_TplusHclose_mean_percent"] == 0.0
    assert item["gross_next_open_to_TplusHclose_mean_percent"] < -6
    assert out["next_open_price_is_source_open_not_verified_fill"] is True


def test_dont_convert_source_price_rows_to_archive_or_trade_records():
    rows = source.fake_response()["data"]
    stats = m.source_row_forward_preview(rows)
    flat = json.dumps(stats, sort_keys=True)
    assert '"date"' not in flat
    assert '"stock_id"' not in flat
    assert '"close"' not in flat
    assert "realized" not in flat
    assert stats["dividend_stock_split_cash_distribution_and_delisted_return_not_adjusted"] is True
    assert stats["nonspike_red_baseline_is_unmatched_and_not_causal_counterfactual"] is True
    assert stats["derived_aggregate_only_no_dates_no_individual_price_or_return_rows"] is True


def test_no_future_source_row_does_not_invent_zero_return():
    rows = copy.deepcopy(source.fake_response()["data"])
    rows[-1]["volume"] = 7000
    result = m._summarize_cohort(rows, [89], 5)
    assert result["all_candidate_dates"] == 1
    assert result["future_price_observable"] == 0
    assert result["right_censored_unpriced"] == 1
    assert result["gross_Tclose_to_TplusHclose_mean_percent"] is None
    assert result["gross_next_open_to_TplusHclose_mean_percent"] is None


def test_reject_60_only_and_duplicate_source_dates():
    rows = source.fake_response()["data"]
    with pytest.raises(ValueError, match="at least 61"):
        m.source_row_forward_preview(rows[:60])
    broken = copy.deepcopy(rows)
    broken[55]["date"] = broken[56]["date"]
    with pytest.raises(ValueError, match="strictly increasing"):
        m.source_row_forward_preview(broken)


def test_reject_promotion_or_censored_count_tampering():
    stats = m.source_row_forward_preview(source.fake_response()["data"])
    stats["real_net_pnl_or_trade_win_rate_estimated"] = True
    with pytest.raises(ValueError, match="cannot certify"):
        m.verify_no_trade_promotion(stats, counted_signals=1, priced_rows=90)
    stats = m.source_row_forward_preview(source.fake_response()["data"])
    stats["horizons_in_source_rows_only"]["T+5"]["red_2x"]["right_censored_unpriced"] = 2
    with pytest.raises(ValueError, match="accounting"):
        m.verify_no_trade_promotion(stats, counted_signals=1, priced_rows=90)


def test_livedata_report_embeds_only_censor_safe_aggregates():
    fake = source.fake_response()
    result = source.report(fake, source_kind="OFFLINE_SYNTHETIC")
    detail = result["gross_source_row_forward_Tplus1_3_5_descriptive_only"]
    assert detail["signal_candidate_n"] == result["confirmed_red_K_volume_2x_quality_check"]["confirmed_red_K_volume_2x_count"]
    assert detail["original_source_bar_count"] == result["priced_rows"]
    assert result["real_executable_fills_or_strategy_PnL_computed"] is False
    assert set(source.output(result)) == {"metadata_only.json", "quality_gate.json"}


def test_verify_bytes_rejects_fake_gross_pnl_or_censored_tampering(tmp_path):
    a = source.report(source.fake_response(), source_kind="OFFLINE_SYNTHETIC")
    for n, v in source.output(a).items():
        (tmp_path / n).write_bytes(v)
    assert source.verify_bytes(tmp_path) == a
    corrupted = copy.deepcopy(a)
    corrupted["gross_source_row_forward_Tplus1_3_5_descriptive_only"]["real_net_pnl_or_trade_win_rate_estimated"] = True
    for n, v in source.output(corrupted).items():
        (tmp_path / n).write_bytes(v)
    with pytest.raises(source.StopSource, match="Gross outcome"):
        source.verify_bytes(tmp_path)
