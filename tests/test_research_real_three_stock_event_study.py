"""Synthetic-only test cases for descriptive real-sample math and anti-lookahead."""
import datetime as dt
import math
import pytest
from research_backtest.real_three_stock_event_study import (
    classify_pre_volume,analyze_bars,summarize,write_csv,
    PINNED,PATTERNS,BLOCKED,HORIZONS,mean
)
from research_backtest.phase1 import event_rows
from research_backtest.pre_volume_patterns import label_fixture_event

def synthetic(n=530,stock="2330",signal_index=510):
    start=dt.date(2020,1,1)
    bars=[]
    for i in range(n):
        price=100.0+i*0.03
        bars.append({
          "date":(start+dt.timedelta(days=i)).isoformat(),"stock_id":stock,
          "open":price,"high":price*1.01,"low":price*.99,
          "close":price*1.002,"volume_shares":1_000_000,
          "turnover_twd":100_000_000.0})
    bars[signal_index]["volume_shares"]=3_000_000
    return bars

def event(bars,signal_index=510):
    x=event_rows(bars,min_history=500)[0]
    assert x["date"]==bars[signal_index]["date"]
    x["action_risk"]="clear_in_list"
    return x

def test_real_pilot_pattern_thresholds_identical_to_fixture_specs():
    bars=synthetic(stock="SYNTHETIC")
    event_i=510
    current=label_fixture_event(bars,event_i,min_history=500)
    labels=classify_pre_volume(bars[:event_i])
    assert current is not None
    assert current["labels"]==labels
    assert set(labels)==set(PATTERNS)

def test_pattern_only_t_minus_one_no_future_leak():
    bars=synthetic()
    before=classify_pre_volume(bars[:510])
    bars[510]["open"]=1
    bars[510]["close"]=10000
    bars[511]["high"]=100000
    bars[511]["close"]=100000
    assert classify_pre_volume(bars[:510])==before

def test_gross_return_uses_next_open_not_signal_close():
    bars=synthetic(signal_index=510)
    signal=event(bars)
    rows=analyze_bars("2330",bars,[signal],evaluate_from="2020-01-01")
    assert len(rows)==1
    r=rows[0]
    assert r["features_asof"]==bars[509]["date"]
    assert r["gross_tplus1open_to_tplus1close"]==pytest.approx(
        bars[511]["close"]/bars[511]["open"]-1)
    assert r["cost_scenario_tplus1"]==pytest.approx(
        (1+r["gross_tplus1open_to_tplus1close"])*(1-.0038)-1)
    assert r["event_t_close_confirmed"] is True
    assert set(PATTERNS).issubset(set(r))

def test_right_censor_events_retain_none_not_zero():
    bars=synthetic(n=514)
    signal=event(bars)
    r=analyze_bars("2330",bars,[signal],evaluate_from="2020-01-01")[0]
    assert r["gross_tplus1open_to_tplus1close"] is not None
    assert r["gross_tplus1open_to_tplus3close"] is not None
    assert r["gross_tplus1open_to_tplus5close"] is None
    assert r["cost_scenario_tplus10"] is None

def test_reconstructed_event_disagrees_if_same_date_price_altered():
    bars=synthetic()
    signal=event(bars)
    signal["close"]=signal["close"]*1.5
    with pytest.raises(ValueError,match="mismatched"):
        analyze_bars("2330",bars,[signal],evaluate_from="2020-01-01")

def test_event_duplicate_and_unsorted_source_rejected():
    bars=synthetic()
    signal=event(bars)
    with pytest.raises(ValueError,match="Event dates not reproducible"):
        analyze_bars("2330",bars,[signal,signal],evaluate_from="2020-01-01")
    with pytest.raises(ValueError,match="Duplicated/unsorted"):
        analyze_bars("2330",[bars[1],bars[0]]+bars[2:],[signal],evaluate_from="2020-01-01")

def test_seven_label_summary_exact_observed_and_censored_counts():
    fake=[]
    for i in range(192):
        row={"stock_id":"2330","archived_event_action_risk":"clear_in_list"}
        row.update({p:i%2==0 for p in PATTERNS})
        for h in HORIZONS:
            row["gross_tplus1open_to_tplus"+str(h)+"close"]=None if i==191 else 0.02
        fake.append(row)
    summary=summarize(fake)
    assert summary["ALL_EVENTS"]["triggered_events"]==192
    assert summary["ALL_EVENTS"]["3"]["observed"]==191
    assert summary["ALL_EVENTS"]["3"]["right_censored"]==1
    assert summary["low_base"]["3"]["observed"]==96
    assert summary["low_base"]["3"]["mean_gross_pct"]==2.0
    assert summary["ALL_EVENTS"]["3"]["mean_cost_scenario_pct"]==pytest.approx(1.6124)
    assert len(PATTERNS)==7

def test_all_sources_pinned_and_no_market_full_backtest_upgrade():
    assert len(PINNED)==6
    assert all(len(s)==64 for s in PINNED.values())
    assert "full_market_backtest_enabled" in BLOCKED
    assert "corporate_actions_adjusted" in BLOCKED
    assert math.isclose(mean([1,3,5]),3)
