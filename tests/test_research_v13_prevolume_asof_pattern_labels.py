"""Synthetic-only V1.3 as-of-T-1 seven-label and missingness tests."""
import copy
import datetime as dt
import pytest
from research_backtest import v13_prevolume_asof_pattern_labels as m

def fixture(n=510):
    start=dt.date(2020,1,1)
    bars=[]
    for k in range(n):
        d=(start+dt.timedelta(days=k)).isoformat()
        bars.append({"date":d,"open":100.,"max":101.,"min":99.,"close":100.,
                     "Trading_Volume":1_000_000,"Trading_money":100_000_000})
    return bars,{r["date"]:i for i,r in enumerate(bars)}

def test_all_labels_strictly_pre_T_no_future_price_leakage():
    bars,cal=fixture()
    before=m.asof_prevolume_patterns(bars,500,cal)
    for field in ("open","max","min","close","Trading_Volume"):
        bars[500][field]=999999.
    assert before==m.asof_prevolume_patterns(bars,500,cal)
    assert before["asof_date"]==bars[499]["date"]
    assert before["all_time_high"] is None
    assert len(before["labels"])==7

def test_swing_resistance_flip_is_Tminus2_breakout_then_Tminus1_retest():
    bars,cal=fixture()
    # prior 20 bars through T-3 have previous high 101.
    bars[498].update({"open":101.,"close":105.,"max":107.,"min":100.})
    bars[499].update({"open":102.,"close":104.,"max":106.,"min":101.})
    a=m.asof_prevolume_patterns(bars,500,cal)
    assert a["labels"]["pre_support_resistance_flip"] is True
    # Breakout failed to hold resistance on retest; not SR flip.
    bars[499].update({"open":100.,"close":100.,"min":98.})
    assert m.asof_prevolume_patterns(bars,500,cal)["labels"]["pre_support_resistance_flip"] is False

def test_prior_fvg_clock_separate_from_T_candle_and_no_ath_inference():
    bars,cal=fixture()
    bars[496]["max"]=100.
    bars[498]["min"]=101.
    bars[498]["open"]=102.
    bars[498]["close"]=102.
    bars[498]["max"]=103.
    assert m.asof_prevolume_patterns(bars,500,cal)["labels"]["pre_bullish_fvg"]
    assert m.asof_prevolume_patterns(bars,500,cal)["all_time_high"] is None

def test_500_prior_daily_bars_and_calendar_are_required():
    bars,cal=fixture()
    r=m.asof_prevolume_patterns(bars,499,cal)
    assert r["state"]=="UNKNOWN_INSUFFICIENT_WARMUP"
    assert all(v is None for v in r["labels"].values())
    del cal[bars[455]["date"]]
    r=m.asof_prevolume_patterns(bars,500,cal)
    assert r["state"]=="UNKNOWN_SESSION_GAP"

def test_invalid_pre_day_cannot_be_labeled_as_no_pattern():
    bars,cal=fixture()
    bars[300]["Trading_Volume"]=0
    r=m.asof_prevolume_patterns(bars,500,cal)
    assert r["state"]=="UNKNOWN_INVALID_TMINUS1_BAR"
    with pytest.raises(ValueError):
        m.pattern_nonexclusive_classification(r["labels"])

def test_flags_can_overlap_no_single_pattern_assignment():
    labels={k:False for k in m.V13_PRE_PATTERN_IDS}
    labels["pre_low_base_120"]=True
    labels["pre_bullish_fvg"]=True
    assert m.pattern_nonexclusive_classification(labels)==(
        "pre_low_base_120","pre_bullish_fvg")

def test_history_threshold_and_index_validation():
    bars,cal=fixture()
    with pytest.raises(ValueError):
        m.asof_prevolume_patterns(bars,500,cal,required_prior_bars=60)
    with pytest.raises(IndexError):
        m.asof_prevolume_patterns(bars,510,cal)
