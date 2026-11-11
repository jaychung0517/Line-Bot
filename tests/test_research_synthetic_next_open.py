"""Synthetic-only execution arithmetic regressions; no real market data."""
import datetime as dt

import pytest

from research_backtest.synthetic_next_open import synthetic_next_open_outcomes


def fixture(next_open=11.0, future_count=11):
    start = dt.date(2024, 1, 1)
    bars = []
    for i in range(61 + future_count):
        o, c, v = (10.0, 10.0, 100.0)
        if i == 60:
            o, c, v = 10.0, 11.0, 500.0
        if i == 61:
            o, c = next_open, next_open
        if i > 61:
            o, c = 11.0, 11.0
        bars.append({"stock_id": "SYNTHETIC", "date": (start + dt.timedelta(days=i)).isoformat(),
                     "open": o, "close": c, "high": max(o, c), "low": min(o, c),
                     "volume_shares": v})
    return bars


def test_open_fill_uses_next_open_not_event_close():
    out = synthetic_next_open_outcomes(fixture(11.05), 60)
    assert out["entry_status"] == "HYPOTHETICAL_OPEN_FILL"
    assert out["hypothetical_entry_price"] == 11.05
    assert out["horizons"]["1"]["gross"] == pytest.approx(0)
    assert out["market_backtest"] is False
    assert out["executable_fill_verified"] is False


def test_open_above_limit_never_assumes_intraday_fill():
    out = synthetic_next_open_outcomes(fixture(11.2), 60)
    assert out["entry_status"] == "NO_FILL_UNCERTAIN"
    assert out["horizons"]["3"]["net"] is None


def test_large_gap_skips_even_if_limit_not_filled():
    out = synthetic_next_open_outcomes(fixture(11.5), 60)
    assert out["entry_status"] == "SKIP_GAP"


def test_missing_next_session_is_right_censored():
    out = synthetic_next_open_outcomes(fixture(future_count=0), 60)
    assert out["entry_status"] == "RIGHT_CENSORED"


def test_short_horizon_observed_long_horizon_censored():
    out = synthetic_next_open_outcomes(fixture(future_count=2), 60)
    assert out["horizons"]["1"]["status"] == "HYPOTHETICAL_NOT_EXECUTABLE"
    assert out["horizons"]["3"]["status"] == "RIGHT_CENSORED"


def test_rejects_non_synthetic_market_rows():
    bars = fixture()
    bars[0]["stock_id"] = "2330"
    with pytest.raises(PermissionError):
        synthetic_next_open_outcomes(bars, 60)


def test_rejects_non_event():
    bars = fixture()
    bars[60]["volume_shares"] = 100
    with pytest.raises(ValueError, match="confirmed"):
        synthetic_next_open_outcomes(bars, 60)


@pytest.mark.parametrize("kwargs", [
    {"max_entry_premium": 0.05, "skip_gap_above": 0.03},
    {"round_trip_cost": -0.1},
    {"skip_gap_above": float("nan")},
])
def test_rejects_invalid_parameters(kwargs):
    with pytest.raises(ValueError):
        synthetic_next_open_outcomes(fixture(), 60, **kwargs)
