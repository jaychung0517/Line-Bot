import datetime as dt
from research_backtest import v13_entry_relaxation_replay as e


def bar(day,op=100,hi=103,lo=99,cl=101):
    return {'date':day,'stock_id':'2330','open':op,'max':hi,'min':lo,'close':cl,
            'Trading_Volume':200000,'Trading_money':20000000}


def inp(next_bar, rest=()):
    d=dt.date(2026,1,1)
    days=[str(d+dt.timedelta(days=i)) for i in range(80)]
    bars=[bar(day) for day in days[:69]]
    bars.append(bar(days[69],op=100,hi=103,lo=99,cl=101))
    next_bar['date']=days[70]
    bars.append(bar(days[70],next_bar['open'],next_bar['max'],next_bar['min'],next_bar['close']))
    for j,p in enumerate(rest):bars.append(bar(days[71+j],**p))
    ev={'date':days[69],'code':'2330','venue_current_2026':'TWSE','signal_T_close':'101','mult_any_max':'2.2'}
    return bars,69,ev,{k:v for k,v in zip(days,range(len(days)))}


def test_stock_tick_boundaries():
    assert [e.next_stock_tick_price(x) for x in (9.99,10,49.95,50,99.9,100,500,1000)]==[10,10.05,50,50.1,100,100.5,501,1005]


def test_open_gt1_le3_enters_B_not_A():
    a=inp({'open':103,'max':104,'min':101.5,'close':103})
    x=e.simulate_entry(*a,'OPEN_LE1',5)
    y=e.simulate_entry(*a,'OPEN_LE3',5)
    assert x['scenario_state']=='NO_ENTRY',x
    assert y['scenario_state']!='NO_ENTRY',y
    assert y['entry_price']==103,y


def test_gt3_retrace_conditional_one_tick_limit():
    a=inp({'open':105,'max':107,'min':101.2,'close':104})
    x=e.simulate_entry(*a,'OPEN_LE3',10)
    y=e.simulate_entry(*a,'OPEN_LE3_OR_GT3_TICK_PULLBACK',10)
    assert x['scenario_state']=='NO_ENTRY',x
    assert y['scenario_state']!='NO_ENTRY',y
    assert y['entry_price']==101.5,y # Tclose 101 => one stock tick +.5
    assert y['entry_certainty']=='DAILY_LOW_TOUCH_ONLY_NOT_CONFIRMED_FILL'
    assert y['max_favorable_R_pre_exit']=='' or float(y['max_favorable_R_pre_exit'])<=1.25


def test_gt3_without_retrace_no_entry():
    a=inp({'open':105,'max':108,'min':102,'close':104})
    x=e.simulate_entry(*a,'OPEN_LE3_OR_GT3_TICK_PULLBACK',5)
    assert x['scenario_state']=='NO_ENTRY'


def test_ema_entries_are_identical_and_original_base_unchanged():
    a=inp({'open':101.5,'max':104,'min':100,'close':102})
    x=e.simulate_entry(*a,'OPEN_LE1',5)
    y=e.simulate_entry(*a,'OPEN_LE1',10)
    z=e.old.simulate(a[0],a[1],a[2],e.policy(5),a[3])
    assert x['scenario_state']==y['scenario_state']
    assert x['scenario_state']==z['scenario_state']
    assert x['entry_price']==z['entry_price']