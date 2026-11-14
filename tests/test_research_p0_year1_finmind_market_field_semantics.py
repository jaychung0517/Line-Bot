"""No-network, synthetic quote semantics cases from published FinMind docs."""
from research_backtest import p0_year1_finmind_market_field_semantics as m


def sample(**override):
    q={"date":"2026-01-15","stock_id":"1623","open":225.92,
       "max":236,"min":227,"close":233.5,
       "Trading_Volume":89956,"Trading_money":20818931}
    q.update(override)
    return q


def test_earlier_emerging_avg_open_is_not_invalid_market_ohlc():
    a=sample()
    assert m.classify_daily_quote(a,"2026-02-01")==m.EMERGING_PREV_AVG
    assert m.classify_daily_quote(a,"2026-01-01")==m.UNRESOLVED_OPEN
    assert m.qualifies_as_verified_twse_tpex_ordinary_bar(a,"2026-02-01") is False


def test_emerging_previous_avg_can_remain_when_no_new_quote_and_no_volume():
    a=sample(open=23.21,max=0,min=0,close=0,
             Trading_Volume=0,Trading_money=0)
    assert m.classify_daily_quote(a,"2026-02-01")==m.EMERGING_PREV_AVG_NO_QUOTE
    assert m.classify_daily_quote(a,None)==m.UNRESOLVED_PARTIAL
    assert not m.price_is_announced_for_market_ohlc(a,None)


def test_announced_ohlc_all_zero_with_and_without_activity():
    no_report=sample(open=0,max=0,min=0,close=0)
    assert m.classify_daily_quote(no_report,None)==m.NO_QUOTE_ACTIVITY
    assert m.classify_daily_quote(sample(open=0,max=0,min=0,close=0,
               Trading_Volume=0,Trading_money=0),None)==m.NO_QUOTE_NO_ACTIVITY
    assert not m.price_is_announced_for_market_ohlc(no_report,None)


def test_close_outside_high_low_is_still_source_review_not_emerging_ok():
    x=sample(open=25,max=20,min=10,close=21)
    assert m.classify_daily_quote(x,"2026-02-01")==m.UNRESOLVED_HLC


def test_good_price_and_volume_is_not_automatic_ordinary_issuer_pit():
    a=sample(open=230,max=236,min=227,close=233.5)
    assert m.classify_daily_quote(a,None)==m.STANDARD_CANDIDATE
    assert m.qualifies_as_verified_twse_tpex_ordinary_bar(a,None) is False
    assert m.P0_GATE=="STOP_REVIEW_REQUIRED"
