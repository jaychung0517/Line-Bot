"""Synthetic-only tests: raw source QA gates and no T+future feature leakage."""
from __future__ import annotations
import csv,io
from research_backtest.diverse_eight_qa_pattern_replay import (
    classify_quality,valid_provider_record,build_summary,encode_csv,
    GROUPS,PATTERNS,OUTPUT_COLS,EXPOST_LIMITS,
)


def source_bar(**kw):
    value={"open":10.0,"max":11.0,"min":9.5,"close":10.5,
           "Trading_Volume":100000,"Trading_money":1000000}
    value.update(kw)
    return value


def test_source_price_zero_and_incoherent_ohlcv_are_invalid():
    assert valid_provider_record(source_bar())
    assert not valid_provider_record(source_bar(open=0))
    assert not valid_provider_record(source_bar(max=9))
    assert not valid_provider_record(source_bar(min=12))
    assert not valid_provider_record(source_bar(Trading_Volume=-1))
    assert not valid_provider_record(source_bar(close=float("nan")))
    assert not valid_provider_record({"date":"2020-01-01"})


def test_expost_pre252_and_post10_invalid_are_separately_tagged():
    pre=classify_quality(500,{248},False,False,True)
    assert pre["raw_pre252_invalid"] is True
    assert pre["raw_post10_invalid"] is False
    assert pre["initial_source_qa_pass"] is False
    assert pre["strict_forward_action_qa_pass"] is False
    beyond=classify_quality(500,{247},False,False,True)
    assert beyond["initial_source_qa_pass"] is True
    post=classify_quality(500,{510},False,False,True)
    assert post["raw_post10_invalid"] is True
    assert post["initial_source_qa_pass"] is False
    safe=classify_quality(500,set(),False,False,True)
    assert safe["initial_source_qa_pass"] is True
    assert safe["strict_forward_action_qa_pass"] is True


def test_dividend_or_right_censor_is_not_imputed_as_clear():
    near=classify_quality(1000,set(),True,False,True)
    assert not near["initial_source_qa_pass"]
    after=classify_quality(1000,set(),False,True,True)
    assert after["initial_source_qa_pass"] is True
    assert after["strict_forward_action_qa_pass"] is False
    unknown=classify_quality(1000,set(),False,None,False)
    assert unknown["initial_source_qa_pass"] is True
    assert not unknown["strict_forward_action_qa_pass"]


def test_pattern_aggregate_keeps_raw_and_quality_denominators():
    rows=[]
    for i in range(3):
        x=dict(stock_id="1101",event_day=f"2020-01-0{i+1}",
               event_year="2020",cohort="cement",pre_features_asof="2019-12-31",
               raw_pre252_invalid=(i==1),raw_post10_invalid=False,
               near_provider_dividend_date=False,
               provider_dividend_date_in_forward_10_bars=(i==2),
               has_forward_10_valid_bars=True,
               initial_source_qa_pass=(i!=1),
               strict_forward_action_qa_pass=(i==0))
        x.update({p:i!=2 for p in PATTERNS})
        x.update({"gross_unfilled_tplus1open_to_tplus"+str(h)+"close":0.02
                  for h in (1,3,5,10)})
        rows.append(x)
    summary=build_summary(rows)
    assert summary["ALL_EVENTS"]["total_source_events"]==3
    assert summary["ALL_EVENTS"]["initial_qa_events"]==2
    assert summary["ALL_EVENTS"]["strict_qa_events"]==1
    assert summary["ALL_EVENTS"]["3"]["observed_strict_qa"]==1
    assert summary["ALL_EVENTS"]["3"]["mean_gross_pct"]==2.0
    assert summary["low_base"]["strict_qa_events"]==1
    assert summary["low_base"]["total_source_events"]==2
    assert summary["low_base"]["by_era"]["MODERN_2020_2025"]==1
    assert len(list(csv.DictReader(io.StringIO(encode_csv(rows).decode()))))==3
    assert all(r in OUTPUT_COLS for r in ("raw_pre252_invalid","strict_forward_action_qa_pass"))


def test_no_unverified_market_or_actual_returns_promotion():
    assert len(PATTERNS)==7 and len(GROUPS)==8
    assert "all_corporate_actions_adjusted" in EXPOST_LIMITS
    assert "tradable_net_pnl_verified" in EXPOST_LIMITS
    assert "ordinary_equity_issuer_pit_verified" in EXPOST_LIMITS
