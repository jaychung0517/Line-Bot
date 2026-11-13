"""Private personal 1-stock D-K source-row T+1/3/5 descriptive response.

One already authorized single-source payload is processed IN MEMORY only.
No market HTTP, original price saving, automated signal trading or claims of
independent venue sessions, corporate-action returns or profitable fills.
Candidate red-2x events are compared against unpaired ordinary red-K dates
inside SAME ticker/date window, only for a BOUNDED descriptive QA.
"""
from __future__ import annotations

import statistics

HORIZONS = (1, 3, 5)
MIN_PRIOR_BARS = 60
WINDOW_IS_PROVISIONAL_SOURCE_ROW_ORDER = True


def _signal(rows: list[dict], index: int) -> bool:
    if index < MIN_PRIOR_BARS:
        raise ValueError("No forward analysis without prior 60 unadjusted source bars")
    current = rows[index]
    if current["close"] <= current["open"] or current["volume"] <= 0:
        return False
    prior = [r["volume"] for r in rows[index-MIN_PRIOR_BARS:index]]
    denominators = (prior[-1], statistics.mean(prior[-5:]), statistics.mean(prior))
    return any(d > 0 and current["volume"] >= 2*d for d in denominators)


def _summarize_cohort(rows: list[dict], signal_indices: list[int], horizon: int) -> dict:
    eligible = [i for i in signal_indices if i + horizon < len(rows)]
    censored = len(signal_indices) - len(eligible)
    if not eligible:
        return {
            "all_candidate_dates": len(signal_indices),
            "future_price_observable": 0,
            "right_censored_unpriced": censored,
            "gross_Tclose_to_TplusHclose_mean_percent": None,
            "gross_Tclose_to_TplusHclose_median_percent": None,
            "gross_next_open_to_TplusHclose_mean_percent": None,
            "gross_next_open_to_TplusHclose_median_percent": None,
            "Tclose_to_future_close_positive_n": 0,
            "next_open_to_future_close_positive_n": 0,
            "gap_over_plus3_percent_next_open_n": 0,
        }
    close_responses = [
        (rows[i+horizon]["close"]/rows[i]["close"] - 1)*100
        for i in eligible
    ]
    next_open_responses = [
        (rows[i+horizon]["close"]/rows[i+1]["open"] - 1)*100
        for i in eligible
    ]
    return {
        "all_candidate_dates": len(signal_indices),
        "future_price_observable": len(eligible),
        "right_censored_unpriced": censored,
        "gross_Tclose_to_TplusHclose_mean_percent": round(statistics.mean(close_responses), 5),
        "gross_Tclose_to_TplusHclose_median_percent": round(statistics.median(close_responses), 5),
        "gross_next_open_to_TplusHclose_mean_percent": round(statistics.mean(next_open_responses), 5),
        "gross_next_open_to_TplusHclose_median_percent": round(statistics.median(next_open_responses), 5),
        "Tclose_to_future_close_positive_n": sum(x > 0 for x in close_responses),
        "next_open_to_future_close_positive_n": sum(x > 0 for x in next_open_responses),
        "gap_over_plus3_percent_next_open_n": sum(
            (rows[i+1]["open"]/rows[i]["close"] - 1) > 0.03 for i in eligible
        ),
    }


def source_row_forward_preview(rows: list[dict]) -> dict:
    """Aggregate WITHOUT prices, dates, individual events or simulated orders.

    Input precondition: original unadjusted K rows are already strictly vetted
    by source validation for finite, positive OHLC, nonnegative volume, unique
    dates and consistent symbol/market. No title/status mutation here.
    """
    if len(rows) <= MIN_PRIOR_BARS:
        raise ValueError("Need at least 61 valid source OHLCV rows")
    ordered = sorted(rows, key=lambda r: r["date"])
    if any(a["date"] >= b["date"] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("Source dates must be strictly increasing")
    signal = [i for i in range(MIN_PRIOR_BARS, len(ordered)) if _signal(ordered, i)]
    red_nonspike = [
        i for i in range(MIN_PRIOR_BARS, len(ordered))
        if ordered[i]["close"] > ordered[i]["open"] and i not in set(signal)
    ]
    overlapping_six_day_clusters = sum(b - a <= 5 for a, b in zip(signal, signal[1:]))
    return {
        "schema": "FUGLE_ONE_STOCK_PRIVATE_GROSS_SOURCE_ROW_FORWARD_V1",
        "source_row_calendar_not_official_venue_verified": True,
        "event_T_date_is_confirmed_redK_volume_2x_without_future_lookahead": True,
        "original_source_bar_count": len(ordered),
        "prior_60_bar_warmup_excluded": MIN_PRIOR_BARS,
        "signal_candidate_n": len(signal),
        "unmatched_same_ticker_red_nonspike_comparison_n": len(red_nonspike),
        "adjacent_signal_T_gap_lte_5_source_rows_pairs": overlapping_six_day_clusters,
        "horizons_in_source_rows_only": {
            "T+"+str(h): {
                "red_2x": _summarize_cohort(ordered, signal, h),
                "red_without_2x_unmatched": _summarize_cohort(ordered, red_nonspike, h),
            } for h in HORIZONS
        },
        "means_and_medians_gross_percent_not_annualized": True,
        "next_open_price_is_source_open_not_verified_fill": True,
        "dividend_stock_split_cash_distribution_and_delisted_return_not_adjusted": True,
        "nonspike_red_baseline_is_unmatched_and_not_causal_counterfactual": True,
        "single_ticker_sample_not_all_market_pattern_profitability": True,
        "derived_aggregate_only_no_dates_no_individual_price_or_return_rows": True,
        "no_additional_source_requests_or_original_price_bytes_persisted": True,
        "real_net_pnl_or_trade_win_rate_estimated": False,
    }


def verify_no_trade_promotion(out: dict, *, counted_signals: int, priced_rows: int) -> None:
    if (out.get("schema") != "FUGLE_ONE_STOCK_PRIVATE_GROSS_SOURCE_ROW_FORWARD_V1"
        or out.get("source_row_calendar_not_official_venue_verified") is not True
        or out.get("signal_candidate_n") != counted_signals
        or out.get("original_source_bar_count") != priced_rows
        or out.get("real_net_pnl_or_trade_win_rate_estimated") is not False
        or out.get("single_ticker_sample_not_all_market_pattern_profitability") is not True
        or out.get("nonspike_red_baseline_is_unmatched_and_not_causal_counterfactual") is not True
        or out.get("derived_aggregate_only_no_dates_no_individual_price_or_return_rows") is not True
        or set(out.get("horizons_in_source_rows_only", {})) != {"T+1", "T+3", "T+5"}
    ):
        raise ValueError("Gross source-row preview cannot certify real strategy efficacy")
    for groups in out["horizons_in_source_rows_only"].values():
        if set(groups) != {"red_2x", "red_without_2x_unmatched"}:
            raise ValueError("Missing bounded source-row cohort")
        for k, s in groups.items():
            if (s["all_candidate_dates"] != (counted_signals if k=="red_2x" else out["unmatched_same_ticker_red_nonspike_comparison_n"])
                or s["future_price_observable"] < 0
                or s["right_censored_unpriced"] < 0
                or s["future_price_observable"] + s["right_censored_unpriced"] != s["all_candidate_dates"]):
                raise ValueError("Future source-row censorship accounting inconsistent")
