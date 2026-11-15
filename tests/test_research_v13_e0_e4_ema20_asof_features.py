"""Synthetic as-of-T EMA20 and five-exit-policy registry contract tests."""
from dataclasses import replace
from datetime import date,timedelta
import pytest
from research_backtest import v13_e0_e4_ema20_asof_features as m

def _bars(N=110, increasing=True):
    start=date(2026,3,1)
    b=[]
    for k in range(N):
        d=(start+timedelta(days=k)).isoformat()
        close=100.+k*.1 if increasing else 111.-k*.1
        b.append({"date":d,"open":close,"max":close+2,"min":close-2,
                  "close":close,"Trading_Volume":100000,
                  "Trading_money":10000000})
    return b

def test_e0_through_e4_are_nine_main_versions_and_legacy_is_only_ablation():
    assert len(m.MAIN_EXIT_POLICY_IDS)==9
    assert len(m.STUDY_ALL_IDS)==11
    assert [sum(p.startswith(s) for p in m.MAIN_EXIT_POLICY_IDS)
            for s in ("E0","E1","E2","E3","E4")]==[2,2,2,2,1]
    E3=m.policy_spec("E3_EMA10")
    assert E3["required_confirmed_prior_highs"]==2
    assert E3["first_target_sell_original_fraction"]==.25
    assert E3["second_target_sell_original_fraction"]==.25
    assert E3["breakeven_after_first_target_partial_fill"]
    assert E3["ema_starts_after"]=="second_target_eod"
    assert m.policy_spec("E3_LEGACY_EMA10")["breakeven_after_first_target_partial_fill"] is False
    assert m.policy_spec("E0_EMA5")["required_confirmed_prior_highs"]==0
    assert m.policy_spec("E1_EMA10")["required_confirmed_prior_highs"]==1
    assert m.policy_spec("E2_EMA10")["required_confirmed_prior_highs"]==2
    assert m.policy_spec("E4_NONE")["ema_exit_period"] is None
    with pytest.raises(ValueError):
        m.policy_spec("E5_EMA5")

def test_t_day_future_bar_will_not_change_past_ema_or_position():
    bars=_bars()
    calendar={r["date"]:j for j,r in enumerate(bars)}
    a=m.asof_stock_ema20(bars,101,calendar)
    assert a["pct"]>0 and a["slope_state"]=="UP"
    bars[102]["close"]=999999.
    bars[102]["max"]=1000000.
    assert m.asof_stock_ema20(bars,101,calendar)==a

def test_downtrend_slope_and_distance_have_correct_direction():
    bars=_bars(increasing=False)
    cal={r["date"]:j for j,r in enumerate(bars)}
    v=m.asof_stock_ema20(bars,99,cal)
    assert v["pct"]<0 and v["slope5"]<0 and v["slope_state"]=="DOWN"

def test_distance_bins_predeclared_with_fixed_boundary_membership():
    assert [m.distance_bin(x) for x in [-99,-5,-2,-.001,0,2,5,99]]==[
        "<-5%","[-5,-2)%","[-2,0)%","[-2,0)%",
        "[0,2)%","[2,5)%",">=5%",">=5%",
    ]
    with pytest.raises(ValueError):
        m.distance_bin(float("nan"))

def test_insufficient_warmup_is_unknown_not_fake_above_or_below():
    bars=_bars()
    cal={r["date"]:j for j,r in enumerate(bars)}
    r=m.asof_stock_ema20(bars,50,cal)
    assert r["state"]=="EMA20_UNKNOWN_WARMUP" and r["ema20"] is None

def test_bad_source_bar_remains_unknown_without_future_imputation():
    bars=_bars()
    cal={r["date"]:j for j,r in enumerate(bars)}
    bars[90]["Trading_Volume"]=0
    v=m.asof_stock_ema20(bars,100,cal)
    assert v["state"]=="EMA20_UNKNOWN_BAR"
    assert v["pct"] is None

def test_missing_session_is_unknown_even_when_ohlc_is_valid():
    bars=_bars()
    cal={r["date"]:j for j,r in enumerate(bars)}
    cal.pop(bars[90]["date"])
    v=m.asof_stock_ema20(bars,100,cal)
    assert v["state"]=="EMA20_UNKNOWN_SESSION_GAP"

def test_invalid_time_window_fails_closed_and_no_future_index():
    bars=_bars()
    cal={r["date"]:j for j,r in enumerate(bars)}
    with pytest.raises(ValueError):
        m.asof_stock_ema20(bars,100,cal,lookback=21,slope_sessions=5)
    with pytest.raises(IndexError):
        m.asof_stock_ema20(bars,len(bars),cal)

def test_same_source_fixed_80bar_ema_smooths_in_uptrend():
    bars=_bars()
    cal={r["date"]:j for j,r in enumerate(bars)}
    r=m.asof_stock_ema20(bars,100,cal)
    assert r["ema20"] < bars[100]["close"] and r["slope5"]>0
    assert r["state"] in ("[0,2)%","[2,5)%",">=5%")
