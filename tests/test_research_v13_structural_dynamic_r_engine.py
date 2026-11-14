"""V1.3 structural R0 & time-stop/trailing tests: no fixed % or fixed-day exit."""
from dataclasses import replace
import pytest
from research_backtest import v13_structural_dynamic_r_engine as m


def spec(**kwargs):
    d={"signal_close":99,"signal_high":105,"prior_completed_k_low":95,
       "pattern_structural_stop":88,"atr14_prior":3.0}
    d.update(kwargs)
    return m.Entry(**d)


def bar(i,op=100,hi=105,lo=96,cl=103,**kw):
    return m.Bar(date=f"2026-10-{i:02d}",open=op,high=hi,low=lo,
                 close=cl,**kw)


def test_structural_anchor_not_fixed_three_percent():
    a=m.choose_anchor(100,spec())
    assert a==(88,"ASOF_PATTERN_STRUCTURAL_ANCHOR")
    assert 100-a[0]==12
    # A breakout far from structure can use LAST COMPLETED K low.
    p=spec(breakout_pattern=True,max_structural_distance_atr=2)
    b=m.choose_anchor(100,p)
    assert b==(95,"PREVIOUS_COMPLETED_K_LOW_AFTER_FAR_STRUCTURE")
    with pytest.raises(ValueError):
        m.choose_anchor(100,spec(breakout_pattern=True,prior_completed_k_low=101,
                                max_structural_distance_atr=2))


def test_day3_with_progress_is_not_forced_exit_even_after_day4():
    bs=[bar(1,op=99,hi=103,lo=98,cl=101),
        bar(2,op=101,hi=103,lo=100,cl=102),
        bar(3,op=103,hi=106,lo=102,cl=104),
        bar(4,op=104,hi=110,lo=103,cl=108)]
    x=m.simulate(spec(),bs,m.Policy(use_breakout_previous_bar_low=False))
    assert x.status=="RIGHT_CENSORED_MORE_SOURCE_REQUIRED"
    assert x.held_days==4
    assert x.initial_R0==11
    assert all(row["effective_stop_today"]==88 for row in x.eod_stop_records)


def test_day3_no_progress_exits_at_day4_open_not_day3_close_or_day4_low():
    bs=[bar(1,op=99,hi=101,lo=98,cl=100),
        bar(2,op=100,hi=101,lo=98,cl=99),
        bar(3,op=99,hi=100,lo=97,cl=98),
        bar(4,op=99,hi=101,lo=87,cl=100)]
    r=m.simulate(spec(),bs,m.Policy(use_breakout_previous_bar_low=False))
    assert r.status=="SIMULATED_EXIT"
    assert r.exit_reason=="CONDITIONAL_TIME_EXIT_NEXT_OPEN"
    assert r.exit_date=="2026-10-04"
    assert r.exit_price==99  # Day4 intraday low87 occurs AFTER open


def test_gap_through_stop_is_worse_than_minus_one_R():
    bs=[bar(1,op=99,hi=103,lo=98,cl=101),
        bar(2,op=84,hi=90,lo=83,cl=86)]
    x=m.simulate(spec(),bs,m.Policy(use_breakout_previous_bar_low=False))
    assert x.exit_price==84
    assert x.exit_reason=="GAP_THROUGH_EFFECTIVE_STOP"
    assert x.net_R < -1


def test_new_trailing_stop_is_next_day_only_and_non_decreasing():
    bs=[bar(1,op=99,hi=110,lo=96,cl=108),
        bar(2,op=100,hi=104,lo=95,cl=101)]
    x=m.simulate(spec(),bs,m.Policy())
    assert x.stop_anchor=="ASOF_PATTERN_STRUCTURAL_ANCHOR"
    assert x.eod_stop_records[0]["effective_stop_today"]==88
    assert x.eod_stop_records[0]["stop_next_day"]==96
    assert x.exit_price==96
    assert x.exit_reason=="INTRADAY_EFFECTIVE_STOP"


def test_unverified_action_censors_without_fake_R_and_ema_is_more_responsive():
    bs=[bar(1,op=99,hi=102,lo=98,cl=100),
        bar(2,op=100,hi=101,lo=98,cl=99,unverified_corporate_action=True)]
    r=m.simulate(spec(),bs)
    assert r.status=="RIGHT_CENSORED_SOURCE_OR_ACTION"
    assert r.net_R is None
    assert m.ema([10,10,10,20],3)==15
    with pytest.raises(ValueError):
        m.ema([10,10],3)


def test_gap_entry_skip_and_no_lookahead():
    a=m.simulate(spec(signal_close=99),[bar(1,op=105,hi=110,lo=99,cl=100)])
    assert a.status=="NOT_FILLED"
    assert a.exit_reason=="GAP_ABOVE_ENTRY_SKIP"
    assert m.FORMAL_INVESTABLE_GATE=="NOT_YET_PIT_CORPORATE_FILLS_VERIFIED"
