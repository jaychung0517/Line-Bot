"""Synthetic-only historical non-event control and no-lookahead tests."""
import datetime as dt

import pytest

from research_backtest.synthetic_baseline import synthetic_historical_baseline


def sample(n=130):
    start = dt.date(2020, 1, 1)
    bars = [dict(stock_id="SYNTHETIC", date=(start + dt.timedelta(days=i)).isoformat(),
                 open=100., high=110., low=90., close=100., volume_shares=100.)
            for i in range(n)]
    if n > 115:
        bars[115]["close"] = 105.
        bars[115]["volume_shares"] = 250.
    if n > 116:
        bars[116]["close"] = 109.
    return bars


def test_controls_are_prior_completed_non_events():
    result = synthetic_historical_baseline(sample(), 115, max_controls=3)
    assert result["event"]["confirmed_event"]
    assert result["control_indices"] == [105, 104, 103]
    assert all(i + 10 <= 115 for i in result["control_indices"])
    assert result["non_event_baseline"]["1"]["count"] == 3
    assert result["non_event_baseline"]["1"]["event_minus_control_net"] == pytest.approx(
        (109 / 105 - 1) * 0.9962)
    assert result["causal_uplift"] is None
    assert result["actionable_signal"] is False


def test_future_changes_do_not_affect_matching():
    a = sample()
    first = synthetic_historical_baseline(a, 115)
    a[117]["close"] = 108.
    a[125]["volume_shares"] = 9000.
    second = synthetic_historical_baseline(a, 115)
    assert first["control_indices"] == second["control_indices"]
    assert {h: x["mean_net"] for h, x in first["non_event_baseline"].items()} == {h: x["mean_net"] for h, x in second["non_event_baseline"].items()}


def test_empty_control_pool_is_explicit():
    a = sample(76)
    a[65]["close"] = 105.
    a[65]["volume_shares"] = 250.
    result = synthetic_historical_baseline(a, 65)
    assert result["control_indices"] == []
    assert result["non_event_baseline"]["1"]["status"] == "NO_MATCH"
    assert result["non_event_baseline"]["1"]["event_minus_control_net"] is None


def test_reject_real_data_and_non_events():
    a = sample()
    a[10]["stock_id"] = "2330"
    with pytest.raises(PermissionError):
        synthetic_historical_baseline(a, 115)
    with pytest.raises(ValueError):
        synthetic_historical_baseline(sample(), 100)


@pytest.mark.parametrize("n", [0, -1, True])
def test_invalid_control_cap(n):
    with pytest.raises(ValueError):
        synthetic_historical_baseline(sample(), 115, max_controls=n)


def test_event_right_censored_control_mean_remains_descriptive():
    a = sample(118)
    result = synthetic_historical_baseline(a, 115)
    assert result["non_event_baseline"]["10"]["status"] == "EVENT_RIGHT_CENSORED"
    assert result["non_event_baseline"]["10"]["event_minus_control_net"] is None
