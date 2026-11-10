"""Synthetic-only, no market-data or external services."""
import datetime as dt
import copy
import pytest
from research_backtest.pre_volume_patterns import PATTERN_NAMES, label_fixture_event


def make_bars(n=502):
    start=dt.date(2020,1,1)
    bars=[]
    for i in range(n):
        bars.append(dict(stock_id='SYNTHETIC',date=str(start+dt.timedelta(days=i)),
                         open=99.5,high=101.,low=99.,close=100.,volume_shares=100))
    bars[500].update(open=100.,close=102.,high=103.,low=99.5,volume_shares=300)
    return bars


def test_candidate_uses_only_t_minus_one_and_labels_not_trades():
    b=make_bars()
    got=label_fixture_event(b,500)
    assert got['features_asof']==b[499]['date']
    assert got['event_date']==b[500]['date']
    assert set(got['labels'])==set(PATTERN_NAMES)
    assert got['all_time_high'] is None and got['returns_or_pnl'] is None
    assert got['fixture_only'] and not got['actionable_signal']
    assert got['volume_ratios']==dict(V1=3.,V5=3.,V60=3.)
    after=copy.deepcopy(b)
    after[501].update(open=2,high=3,low=1,close=2,volume_shares=999999)
    assert label_fixture_event(after,500)==got
    after[500]['high']=999
    assert label_fixture_event(after,500)==got  # high of T is not a pre-event feature


def test_no_nonred_or_insufficient_event():
    b=make_bars()
    assert label_fixture_event(b,499) is None
    b[500]['volume_shares']=199
    assert label_fixture_event(b,500) is None
    b[500]['volume_shares']=300
    b[500]['close']=b[500]['open']
    assert label_fixture_event(b,500) is None
    with pytest.raises(ValueError):
        label_fixture_event(b,500,min_history=100)


def test_reject_real_stock_data():
    b=make_bars()
    b[100]['stock_id']='2330'
    with pytest.raises(PermissionError):
        label_fixture_event(b,500)


def test_spring_after_support_sweep():
    b=make_bars()
    b[499].update(open=98.5,high=101,low=98,close=100)
    labels=label_fixture_event(b,500)['labels']
    assert labels['spring_reclaim']


def test_three_candle_bullish_fvg_before_t():
    b=make_bars()
    b[497]['high']=99.5
    b[497]['open']=99.2;b[497]['close']=99.3;b[497]['low']=99
    b[499].update(open=100.3,high=101.5,low=100.,close=101)
    assert label_fixture_event(b,500)['labels']['bullish_fvg']


def test_prior_breakout_is_not_all_time_high():
    b=make_bars()
    b[499].update(open=101.,high=103.,low=100.,close=102.)
    flags=label_fixture_event(b,500)
    assert flags['labels']['prior_20d_breakout']
    assert flags['labels']['prior_52w_breakout']
    assert flags['all_time_high'] is None


def test_support_resistance_flip_retest():
    b=make_bars()
    b[498].update(open=100,high=103,low=99,close=102)
    b[499].update(open=101,high=103,low=101,close=102)
    assert label_fixture_event(b,500)['labels']['support_resistance_flip']
    b[499]['low']=98
    assert not label_fixture_event(b,500)['labels']['support_resistance_flip']


def test_low_base_requires_low_120d_position():
    b=make_bars()
    b[400]['high']=120
    assert label_fixture_event(b,500)['labels']['low_base']
    b[400]['high']=101
    assert not label_fixture_event(b,500)['labels']['low_base']


def test_momentum_requires_prior_uptrend():
    b=make_bars()
    for i in range(480,499):
        b[i].update(open=101,high=104,low=100,close=102)
    b[499].update(open=107,high=110,low=106,close=108)
    assert label_fixture_event(b,500)['labels']['breakout_momentum']
