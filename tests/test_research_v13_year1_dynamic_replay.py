import datetime as dt
from research_backtest import v13_year1_dynamic_replay as m

def bar(day,open=100,max=102,min=99,close=101,volume=100000):
 return {'date':day,'stock_id':'2330','open':open,'max':max,'min':min,
         'close':close,'Trading_Volume':volume,'Trading_money':10000000}

def inputs(after):
 day0=dt.date(2026,8,1)
 dates=[str(day0+dt.timedelta(days=i)) for i in range(70+len(after))]
 bars=[bar(d) for d in dates[:69]]
 bars.append(bar(dates[69],open=101,max=104,min=100,close=103,volume=210000))
 for i,item in enumerate(after):bars.append(bar(dates[70+i],**item))
 ev={'date':dates[69],'code':'2330','venue_current_2026':'TWSE',
     'signal_T_close':'103','mult_any_max':'2.1'}
 cal={d:i for i,d in enumerate(dates)}
 policy={'name':'SYNTHETIC_DYNAMIC','far_atr':2.5,'max_atr':4,'breakeven_R':1,
         'ema_trail':0,'minimum_progress_R':0,'observe_max':30}
 return bars,69,ev,policy,cal

def test_structure_not_fixed_pct_and_next_day_stop_no_mfe_after_exit():
 i=inputs([{'open':101,'max':110,'min':100,'close':107},
           {'open':105,'max':115,'min':98,'close':102}])
 x=m.simulate(*i)
 assert x['scenario_state']=='EXIT_SIMULATED' and x['reason']=='STRUCTURAL_STOP_TOUCHED_INTRADAY',x
 assert x['entry_price']==101 and x['initial_stop']==99 and x['exit_price']==101.3838,x
 assert x['max_favorable_R_pre_exit']==4.5,x
 assert x['initial_risk_pct']!=3

def test_conditional_time_exit_day4_open_not_day3_close_or_day4_low():
 i=inputs([{'open':101,'max':103,'min':100,'close':101},
           {'open':101,'max':103,'min':100,'close':100},
           {'open':100,'max':102,'min':99.5,'close':99.5},
           {'open':100,'max':105,'min':80,'close':100}])
 x=m.simulate(*i)
 assert x['scenario_state']=='EXIT_SIMULATED' and x['reason']=='CONDITIONAL_DAY3_PROGRESS_TIME_NEXT_OPEN',x
 assert x['held_days']==4 and x['exit_price']==100,x

def test_keep_winners_and_right_censor_without_forced_30d_sale():
 i=inputs([{'open':101 if k==0 else 105,'max':109,'min':104 if k>0 else 100,'close':106}
           for k in range(35)])
 x=m.simulate(*i)
 assert x['scenario_state']=='RIGHT_CENSORED',x
 assert x['reason']=='RIGHT_CENSORED_OBSERVATION_MAX_NO_FORCED_EXIT',x
 assert x['net_R']=='',x

def test_outcome_bins_fixed_prior_and_sha_registry():
 assert [m.volbin(x) for x in [2,2.5,3,4,5,6,8,10]]==['2-2.5','2.5-3','3-4','4-5','5-6','6-8','8-10','10+']
 assert m.PERIOD==('2025-11-13','2026-11-13')
 assert len(m.PROVENANCE)==7