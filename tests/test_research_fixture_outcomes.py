"""Offline synthetic-only tests for descriptive forward returns."""
import datetime as dt

import pytest

from research_backtest.fixture_outcomes import fixture_outcomes


def bars(count=80):
    start = dt.date(2020, 1, 1)
    return [
        dict(stock_id="SYNTHETIC", date=(start + dt.timedelta(days=i)).isoformat(),
             open=100.0, high=110.0, low=90.0, close=100.0,
             volume_shares=100.0)
        for i in range(count)
    ]


def test_event_and_returns_without_forward_selection():
    data = bars()
    data[65]["close"] = 105
    data[65]["volume_shares"] = 200
    data[66]["close"] = 110
    result = fixture_outcomes(data, 65)
    assert result["confirmed_event"] is True
    assert result["volume_ratios"] == (2.0, 2.0, 2.0)
    assert result["horizons"]["1"]["gross"] == pytest.approx(110 / 105 - 1)
    assert result["horizons"]["1"]["net"] == pytest.approx(110 / 105 * 0.9962 - 1)
    assert result["causal_uplift"] is None
    assert result["actionable_signal"] is False


def test_right_censoring_is_explicit():
    data = bars(68)
    result = fixture_outcomes(data, 65)
    assert result["horizons"]["1"]["status"] == "OBSERVED"
    assert result["horizons"]["3"] == {
        "status": "RIGHT_CENSORED", "gross": None, "net": None
    }


def test_no_forward_lookahead_for_confirmation():
    data = bars()
    data[65]["volume_shares"] = 200
    data[66]["close"] = 109
    result = fixture_outcomes(data, 65)
    assert result["confirmed_event"] is False


@pytest.mark.parametrize("bad", [float("nan"), -0.01, 1.0, float("inf")])
def test_invalid_cost_rejected(bad):
    with pytest.raises(ValueError):
        fixture_outcomes(bars(), 65, round_trip_cost=bad)


def test_real_data_and_unsorted_dates_rejected():
    data = bars()
    data[10]["stock_id"] = "2330"
    with pytest.raises(PermissionError):
        fixture_outcomes(data, 65)
    data = bars()
    data[10]["date"] = data[9]["date"]
    with pytest.raises(ValueError):
        fixture_outcomes(data, 65)


def test_zero_reference_volume_not_infinite_ratio():
    data = bars()
    for row in data[:65]:
        row["volume_shares"] = 0
    data[65]["volume_shares"] = 500
    data[65]["close"] = 105
    result = fixture_outcomes(data, 65)
    assert result["volume_ratios"] == (None, None, None)
    assert result["confirmed_event"] is False
