"""Deterministic offline tests: no external quotes, secrets or network."""
import csv
import datetime as dt
from pathlib import Path
import pytest
from research_backtest.phase1 import BAR_FIELDS, EVENT_FIELDS, event_rows, normalize_bars, write_csv


def bars(n=501, volume=1000):
    start=dt.date(2020,1,1)
    return [dict(zip(BAR_FIELDS, (str(start+dt.timedelta(days=i)), '2330', 10., 12., 9., 11., volume, 12000.))) for i in range(n)]


def test_lookbacks_exclude_signal_day():
    b=bars(); b[-1]['volume_shares']=3000
    e=event_rows(b,500,action_dates=set())
    assert len(e)==1
    assert (e[0]['vr1'],e[0]['vr5'],e[0]['vr60'])==(3.,3.,3.)
    assert e[0]['matched']=='V1+V5+V60'


def test_min_history_and_red_k():
    b=bars(); b[-1]['volume_shares']=3000
    assert event_rows(b,501)==[]
    b[-1]['close']=10.
    assert event_rows(b,500)==[]


def test_zero_previous_day_and_no_false_infinity():
    b=bars(); b[-2]['volume_shares']=0; b[-1]['volume_shares']=3000
    e=event_rows(b,500)
    assert len(e)==1 and e[0]['vr1'] is None
    assert 'V1' not in e[0]['matched']


def test_liquidity_class_and_action_risk():
    b=bars(volume=400000); b[-1]['volume_shares']=800000
    e=event_rows(b,500,{b[-2]['date']})
    assert len(e)==1
    assert e[0]['L1'] and not e[0]['L2'] and e[0]['L3'] and e[0]['L4']
    assert e[0]['action_risk']=='near_action'
    assert event_rows(b,500,None)[0]['action_risk']=='unknown'


def test_normalization_rejects_invalid_and_duplicate_dates():
    valid=dict(date='2024-01-02',open=10,max=12,min=9,close=11,Trading_Volume=500000,Trading_money=5000000)
    bad={**valid,'date':'2024-01-03','max':8}
    output, problems=normalize_bars([valid,bad],'2330')
    assert len(output)==1 and problems['invalid_ohlcv']==1
    with pytest.raises(ValueError,match='duplicate date'):
        normalize_bars([valid,valid],'2330')


def test_csv_reproducibility(tmp_path: Path):
    b=bars(); b[-1]['volume_shares']=3000
    e=event_rows(b,500)
    p=tmp_path/'events.csv'
    assert write_csv(p,EVENT_FIELDS,e)==write_csv(p,EVENT_FIELDS,e)
    with p.open(encoding='utf-8',newline='') as f:
        assert len(list(csv.DictReader(f)))==1


def test_event_evaluation_window():
    b=bars(); b[-1]['volume_shares']=3000
    assert event_rows(b,500,evaluate_from='2030-01-01')==[]
    assert len(event_rows(b,500,evaluate_from='2020-01-01'))==1


def test_invalid_row_example():
    record=dict(date='2024-01-02',open=10,max=8,min=9,close=11,Trading_Volume=500000,Trading_money=5000000)
    examples=[]
    output, issues=normalize_bars([record],'2317',examples)
    assert not output and issues['invalid_ohlcv']==1 and examples[0]['date']=='2024-01-02'
