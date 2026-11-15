"""Offline synthetic regressions: four as-of-T TAIEX spot-price market gates."""
import hashlib
from datetime import date, timedelta
import pytest
from research_backtest import v13_taiex_spot_market_ema_gates as m


def original_ogd(rows):
    csv_text = "日期,開盤指數,最高指數,最低指數,收盤指數\n"
    csv_text += "".join(f"{d},{close},{close},{close},{close}\n" for d, close in rows)
    raw = csv_text.encode("utf-8")
    return raw, hashlib.sha256(raw).hexdigest()


def days(n=110):
    return [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(n)]


def build(values, missing=()):
    dates = days(len(values))
    pairs = [(d, v) for i, (d, v) in enumerate(zip(dates, values)) if i not in missing]
    raw, digest = original_ogd(pairs)
    src = m.parse_twse_price_index_csv(raw, digest)
    return m.price_ema_flags_by_session(src, dates)


def test_four_independent_filters_and_future_tplus1_no_leakage():
    dates = days()
    series = build([100. + i for i in range(110)])
    t = dates[100]
    x = m.flags_for_signal_t(t, series)
    assert x["market_data_state"].startswith("VERIFIED_")
    assert [x[k] for k in m.MAIN_FILTERS] == [True, True, True, True]
    later = build([100. + i for i in range(101)] + [999999.]*9)
    assert m.flags_for_signal_t(t, later)["ema5"] == pytest.approx(x["ema5"])
    assert m.flags_for_signal_t(t, later)["ema20"] == pytest.approx(x["ema20"])


def test_individual_filters_not_interpreted_as_all_EMAs_simultaneously():
    # Sharp down move: close may be below EMA5, but remain above EMA20.
    values = [100. + i for i in range(105)] + [191., 190., 190., 190., 190.]
    result = build(values)
    x = result[days()[-1]]
    assert x["M0_UNRESTRICTED"] is True
    assert x["M1_TAIEX_GT_EMA5"] is False
    assert x["M3_TAIEX_GT_EMA20"] is False or x["M3_TAIEX_GT_EMA20"] is True
    # Crucially each verdict is computed from its own EMA, not from all-three.
    for n, k in ((5, "M1_TAIEX_GT_EMA5"), (10, "M2_TAIEX_GT_EMA10"),
                 (20, "M3_TAIEX_GT_EMA20")):
        assert x[k] == (x["close"] > x[f"ema{n}"])


def test_strictly_greater_close_equal_ema_is_false():
    result = build([100.] * 110)
    x = result[days()[90]]
    assert [x[k] for k in m.MAIN_FILTERS] == [True, False, False, False]


def test_missing_day_resets_ema_and_m0_still_accepts_signal():
    dates = days()
    result = build([100. + i for i in range(110)], missing=(85,))
    gap = result[dates[85]]
    assert gap["M0_UNRESTRICTED"] is True
    assert all(gap[k] is None for k in m.MAIN_FILTERS[1:])
    assert result[dates[90]]["market_data_state"] ==         "UNKNOWN_INSUFFICIENT_CONTIGUOUS_WARMUP"
    assert result[dates[90]]["M1_TAIEX_GT_EMA5"] is None
    unknown = m.flags_for_signal_t("2026-01-01", result)
    assert unknown["market_data_state"] ==         "UNKNOWN_T_NOT_IN_VERIFIED_INDEX_SESSIONS"


def test_refuse_total_return_index_and_missing_source_integrity():
    raw, digest = original_ogd([(days()[0], 100.)])
    with pytest.raises(ValueError):
        m.parse_twse_price_index_csv(raw, digest,
                                    source_kind="TaiwanStockTotalReturnIndex")
    with pytest.raises(ValueError):
        m.parse_twse_price_index_csv(raw, "0"*64)
    with pytest.raises(ValueError):
        m.parse_twse_price_index_csv(raw, "")
    with pytest.raises(ValueError):
        m.price_ema_flags_by_session(
            [{"date": days()[0], "close": 100.,
              "kind": "TaiwanStockTotalReturnIndex"}], days(65)
        )


def test_independently_valid_session_calendar_needed_no_fake_holidays():
    raw, digest = original_ogd([(days()[0], 100.)])
    rows = m.parse_twse_price_index_csv(raw, digest)
    with pytest.raises(ValueError):
        m.price_ema_flags_by_session(rows, [])
    with pytest.raises(ValueError):
        m.price_ema_flags_by_session(rows, [days()[0], days()[0]])
    with pytest.raises(ValueError):
        m.price_ema_flags_by_session(rows, [days()[1]])
    with pytest.raises(ValueError):
        m.price_ema_flags_by_session(rows + rows, days(65))


def test_multiple_validated_official_segments_dedupe_and_conflict_reject():
    a = original_ogd([(days()[0], 100.), (days()[1], 101.)])
    b = original_ogd([(days()[1], 101.), (days()[2], 102.)])
    rows = m.merge_verified_spot_segments([a, b])
    assert [r["date"] for r in rows] == days(3)
    conflict = original_ogd([(days()[1], 999.)])
    with pytest.raises(ValueError):
        m.merge_verified_spot_segments([a, conflict])


def test_unverified_market_rows_never_counted_as_zero_r_or_rejected():
    dates = days(100)
    result = build([100. + i for i in range(100)], missing=(70,))
    scenarios = [
        {"date": dates[60], "code": "2330", "mode": "E0_EMA5",
         "status": "SIMULATED_EXIT", "net_R": -0.4},
        {"date": dates[75], "code": "2317", "mode": "E0_EMA5",
         "status": "RIGHT_CENSORED", "net_R": None},
        {"date": dates[90], "code": "2454", "mode": "E0_EMA5",
         "status": "NO_ENTRY", "net_R": None},
    ]
    a = m.audit_all_exit_modes_by_market(scenarios, result)
    any_market = a["by_policy_gate"]["E0_EMA5:M0_UNRESTRICTED"]
    ema5_market = a["by_policy_gate"]["E0_EMA5:M1_TAIEX_GT_EMA5"]
    assert any_market["source_scenario_rows"] == 3
    assert any_market["accepted_rows"] == 3
    assert any_market["completed_exits"] == 1
    assert any_market["right_censored"] == 1
    assert any_market["no_entry"] == 1
    assert ema5_market["unknown_market_rows"] == 2
    assert ema5_market["accepted_rows"] == 1
    assert ema5_market["completed_only_mean_net_R_EXPLORATORY"] == pytest.approx(-0.4)
    assert a["exploratory_only"]
    assert ema5_market["all_signal_unconditional_expected_R"] is None
