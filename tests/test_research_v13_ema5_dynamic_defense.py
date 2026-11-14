"""Synthetic offline checks: EMA5 early risk release, no future leak, unchanged entry.

No FinMind download, market source publishing, broker orders or PDF reads.
"""
import datetime as dt
import inspect

from research_backtest import v13_year1_dynamic_replay as m


def make_bars(after):
    dates=[str(dt.date(2026,8,1)+dt.timedelta(days=i)) for i in range(70+len(after))]
    def make(day,**kw):
        x={"date":day,"stock_id":"2330","open":100,"max":102,"min":99,
           "close":101,"Trading_Volume":100000,"Trading_money":10000000}
        x.update(kw)
        return x
    bars=[make(d) for d in dates[:69]]
    bars.append(make(dates[69],open=101,max=104,min=100,close=103,Trading_Volume=210000))
    for i,row in enumerate(after):bars.append(make(dates[70+i],**row))
    event={"date":dates[69],"code":"2330","venue_current_2026":"TWSE",
           "signal_T_close":"103","mult_any_max":"2.1"}
    cal={day:i for i,day in enumerate(dates)}
    def policy(n):return {"name":"TEST_EMA"+str(n),"far_atr":2.5,
             "max_atr":4.0,"breakeven_R":1.0,
             "ema_trail":n,"minimum_progress_R":0,"observe_max":30}
    return bars,69,event,cal,policy


def test_ema5_can_release_risk_before_ema10_without_same_day_lookahead():
    bars,idx,ev,calendar,policy=make_bars([
      {"open":101,"max":112,"min":100,"close":109},
      {"open":107,"max":111,"min":103,"close":106},
      {"open":107,"max":109,"min":104,"close":108},
      {"open":107,"max":108,"min":105,"close":106}
    ])
    a=m.simulate(bars,idx,ev,policy(5),calendar)
    b=m.simulate(bars,idx,ev,policy(10),calendar)
    assert a["entry_price"]==b["entry_price"]==101
    assert a["initial_stop"]==b["initial_stop"]==99
    assert a["exit_date"]==bars[idx+2]["date"]
    assert a["held_days"]==2
    assert a["exit_price"]>a["initial_stop"]
    assert b["scenario_state"]=="RIGHT_CENSORED"
    assert b["held_days"]==4


def test_ema5_does_not_change_entry_limit_or_3pct_gap_rejection():
    bars,idx,ev,calendar,policy=make_bars([
      {"open":105,"max":112,"min":103,"close":110}
    ])
    for n in (5,10):
        x=m.simulate(bars,idx,ev,policy(n),calendar)
        assert x["scenario_state"]=="NO_ENTRY"
        assert x["reason"]=="OPEN_ABOVE_LIMIT_PLUS1PCT"  # open +1.94%

    bars[idx+1]["open"]=107
    for n in (5,10):
        x=m.simulate(bars,idx,ev,policy(n),calendar)
        assert x["reason"]=="GAP_GT_3PCT"


def test_existing_frozen_five_policy_run_is_default():
    assert inspect.signature(m.run).parameters["with_ema5"].default is False
    assert "EMA5" not in [x for x in m.PROVENANCE]
    assert m.PERIOD==("2025-11-13","2026-11-13")
