"""Synthetic checks for 8053 six official periods and original 194 T/H statuses.

No network, source archive or real market data accessed by pytest.
"""
import json
import pytest
from research_backtest import historic8053_six_official_sample_event_path_link as m


def test_two_independent_original_sha_roots_pinned():
    assert m.CODE=="8053"
    assert m.OFFICIAL_SHA=="636e2d776bc216b2e26ae8ba2c38aa23215e1052a7f00af14df6a7d9211d376a"
    assert m.PRICE_SHA=="5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
    assert m.HORIZONS==(1,3,5,10)


def test_bad_original_private_16_code_source_zip_fail_closed():
    with pytest.raises(ValueError,match="SHA"):
        m.original_events(b"invalid")


def test_bad_original_official_six_day_source_zip_fail_closed():
    with pytest.raises(ValueError,match="SHA"):
        m.approved_official_samples(b"invalid")


def test_six_source_sample_days_are_exact_unpriced_originals():
    assert len(m.SAMPLES)==6
    assert {d for d,_,_ in m.SAMPLES}=={
        "2012-10-17","2013-11-29","2014-09-23",
        "2015-09-17","2016-03-09","2016-03-11"}
    assert dict((day,(volume,money)) for day,volume,money in m.SAMPLES)["2016-03-11"]==(50,54)
    assert "real_order_fill_verified" in m.FIELDS[-1]


def test_one_frozen_event_can_cross_TWO_official_periodic_source_days():
    # Real original T=2016-03-02, T+5 subsequent valid K=2016-03-17,
    # between source recorded March 09 and March 11 unpriced rows.
    t="2016-03-02"
    future="2016-03-17"
    samples=sorted(d for d,_,_ in m.SAMPLES if t<d<future)
    assert samples==["2016-03-09","2016-03-11"]
    assert len(samples)==2


def test_no_asset_prices_or_retrospective_returns_in_derived_ledger_columns():
    assert not ({"open","high","low","close","raw_price","gross_return","pnl"} & set(m.FIELDS))
    assert "return" not in "_".join(m.FIELDS).lower()
    assert "real_order_fill_verified" in m.FIELDS[-1]
    assert "future_quality_flag_is_EXPOST_not_Tclose_signal" in m.FIELDS


def test_expost_ledger_source_failure_not_parsed_as_unaffected():
    with pytest.raises(ValueError,match="SHA"):
        m.calculate(b"not_original",b"not_official")
