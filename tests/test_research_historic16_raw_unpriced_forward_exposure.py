"""Synthetic local tests for original 16-code source event vs raw row semantics."""
import pytest
from research_backtest import historic16_raw_unpriced_forward_exposure as m


def record(day, volume, money, op, high, low, close):
    return {
        "date":day,"stock_id":"8053","Trading_Volume":volume,
        "Trading_money":money,"open":op,"max":high,"min":low,
        "close":close,
    }


def test_source_zero_volume_no_price_is_not_executable():
    r=record("2012-05-23",0,0,0,0,0,0)
    assert m.row_class(r)==m.STOCK_UNPRICED_ZERO


def test_positive_reported_volume_with_no_OHLC_is_not_proof_of_trade():
    # Real private source examples 8053 / 8705 / 5505 have nonzero
    # provider Trading_Volume and Trading_money despite all price fields zero.
    r=record("2012-10-17",200,356,0,0,0,0)
    assert m.row_class(r)==m.STOCK_UNPRICED_POSITIVE
    assert m.row_class(record("2005-03-11",196,6921,0,0,0,0))==m.STOCK_UNPRICED_POSITIVE


def test_regular_positive_source_bars_have_valid_prices():
    assert m.row_class(record("2012-10-18",60000,2550000,43,44,42,43.5))==m.STOCK_VALID


def test_zero_volume_with_positive_price_is_not_fake_complete_bar():
    with pytest.raises(ValueError,match="schema"):
        m.row_class(record("2012-10-18",0,0,43,44,42,43.5))
    with pytest.raises(ValueError,match="schema"):
        m.row_class(record("2012-10-18",0,5,0,0,0,0))


def test_positive_volume_but_partial_price_is_ambiguous_and_fails_closed():
    with pytest.raises(ValueError,match="schema"):
        m.row_class(record("2012-10-17",200,356,0,2,0,0))
    with pytest.raises(ValueError,match="schema"):
        m.row_class(record("2012-10-17",200,0,0,0,0,0))


def test_negative_nan_or_missing_provider_source_denied():
    with pytest.raises(ValueError,match="nonfinite"):
        m.row_class(record("2012-10-17",float("nan"),356,0,0,0,0))
    with pytest.raises(ValueError,match="Negative"):
        m.row_class(record("2012-10-17",-200,356,0,0,0,0))
    with pytest.raises(ValueError,match="Missing"):
        m.row_class({"date":"2012-10-17"})


def test_h_one_future_valid_bar_may_hide_many_source_reports():
    raw=[
        record("2012-10-17",10000,500000,5,5,5,5),
        record("2012-10-18",0,0,0,0,0,0),
        record("2012-10-19",200,1000,0,0,0,0),
        record("2012-10-22",11000,480000,5,5,4.5,4.7),
        record("2012-10-23",12000,500000,4.7,4.9,4.5,4.9),
    ]
    kinds=[m.row_class(r) for r in raw]
    norm=[{"date":r["date"]} for r,k in zip(raw,kinds) if k==m.STOCK_VALID]
    original={r["date"]:i for i,r in enumerate(raw)}
    ni={r["date"]:i for i,r in enumerate(norm)}
    one=m.count_event_path(original,ni,kinds,raw,norm,"2012-10-17",1)
    assert one=={"zero":1,"positive":1,"skipped_total":2}
    two=m.count_event_path(original,ni,kinds,raw,norm,"2012-10-17",1)
    assert two==one


def test_future_k_source_censor_preserves_original_event_denominator():
    raw=[record("2012-10-17",1000,10000,5,6,4,5)]
    norm=[{"date":"2012-10-17"}]
    assert m.count_event_path({"2012-10-17":0},{"2012-10-17":0},
                              [m.STOCK_VALID],raw,norm,"2012-10-17",5) is None


def test_disallows_retrospective_false_market_sessions_and_unpinned_zip():
    assert m.HORIZONS==(1,3,5,10)
    assert m.BASELINES["red_2x_source_signal_dates"]==2232
    assert m.BASELINES["unpriced_raw_rows_total"]==217
    assert m.EXPECTED_HORIZONS[5]==(2217,15,49,39,17)
    with pytest.raises(ValueError,match="SHA256"):
        m.compute(b"tampered")
    with pytest.raises(ValueError,match="Unsupported"):
        m.count_event_path({}, {}, [], [], [], "2012-10-17", 7)
