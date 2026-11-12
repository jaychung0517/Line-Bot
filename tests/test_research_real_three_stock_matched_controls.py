"""Fully offline toy controls/anti-PIT regression."""
import datetime as dt,csv,io
import pytest
from research_backtest.real_three_stock_matched_controls import (
    controls_for_stock,pair_group,summary_for_pairs,output_csv,GROUPS,SAFETY,EXPOSURE)

def sequence(n=585):
    t=dt.date(2022,1,1);out=[]
    for i in range(n):
        p=50+i/1000
        out.append(dict(date=str(t+dt.timedelta(days=i)),stock_id="2330",
           open=p,high=p*1.01,low=p*.99,close=p*1.002,
           volume_shares=1000000,turnover_twd=50000000))
    return out

def event(rows,i,**flags):
    d=dict(date=rows[i]["date"],stock_id="2330",features_asof=rows[i-1]["date"],
      archived_event_action_risk="unknown")
    d.update({p:False for p in GROUPS if p!="ALL_EVENTS"});d.update(flags)
    return d

def test_nearby_spikes_removed():
    b=sequence();b[510]["volume_shares"]=3000000
    c=controls_for_stock(b,{510})
    ids={i for i,_ in c}
    assert 521 in ids and all(abs(i-510)>EXPOSURE for i in ids)

def test_matching_requires_same_prior_pattern_and_nearest():
    b=sequence();i=510;idx={"2330":{r["date"]:j for j,r in enumerate(b)}}
    c={"2330":[(521,{"low_base":False}),(522,{"low_base":True}),(523,{"low_base":True})]}
    p=pair_group("low_base",[event(b,i,low_base=True)],{"2330":b},c,idx)[0]
    assert p["nonspike_control_day"]==b[522]["date"]
    assert p["pair_status"]=="MATCHED"
    a=pair_group("ALL_EVENTS",[event(b,i)],{"2330":b},c,idx)[0]
    assert a["nonspike_control_day"]==b[521]["date"]

def test_explicit_unmatched_and_censored():
    b=sequence();idx={"2330":{r["date"]:j for j,r in enumerate(b)}}
    c={"2330":[(525,{})]}
    a,z=event(b,510),event(b,512)
    result=pair_group("ALL_EVENTS",[a,z],{"2330":b},c,idx)
    assert [r["pair_status"] for r in result]==["MATCHED","NO_MATCHING_CONTROL"]
    summary=summary_for_pairs(sum((pair_group(k,[a,z],{"2330":b},c,idx) for k in GROUPS),[]))
    assert summary["ALL_EVENTS"]["paired"]==1
    assert summary["ALL_EVENTS"]["no_matched_control"]==1
    assert summary["ALL_EVENTS"]["3"]["matched_with_both_forward_endpoints"]==1
    assert len(list(csv.DictReader(io.StringIO(output_csv(result).decode()))))==2
    e=pair_group("ALL_EVENTS",[event(b,len(b)-2)],{"2330":b},{"2330":[]},idx)[0]
    assert e["pair_status"]=="EVENT_T3_RIGHT_CENSORED"
    assert e["paired_h3_gross_difference"] is None

def test_future_outcome_does_not_change_selected_control():
    b=sequence();idx={"2330":{r["date"]:j for j,r in enumerate(b)}}
    options={"2330":[(525,{})]};e=event(b,510)
    first=pair_group("ALL_EVENTS",[e],{"2330":b},options,idx)[0]
    b[526]["close"]*=1.2
    second=pair_group("ALL_EVENTS",[e],{"2330":b},options,idx)[0]
    assert first["nonspike_control_day"]==second["nonspike_control_day"]
    assert first["paired_h1_gross_difference"]!=second["paired_h1_gross_difference"]

def test_no_upgrade_to_market_trading_claims():
    assert len(GROUPS)==8
    assert {"full_market_backtest_enabled","causal_pattern_effect_verified",
            "trade_fill_verified","matched_controls_pit_verified"}.issubset(SAFETY)

def test_actual_upstream_pilot_return_signature_is_manifest_then_events():
    from research_backtest.real_three_stock_matched_controls import (
        EXPECTED_SPIKES,validate_prior_pilot_result)
    manifest={"event_count":EXPECTED_SPIKES,"full_market_backtest_enabled":False}
    observations=[{"stock_id":"SYNTHETIC"} for _ in range(EXPECTED_SPIKES)]
    header,events=validate_prior_pilot_result((manifest,observations))
    assert header is manifest and events is observations
    with pytest.raises(ValueError,match="prior real pilot evidence drifted"):
        validate_prior_pilot_result((observations,manifest))
    with pytest.raises(ValueError,match="prior real pilot evidence drifted"):
        validate_prior_pilot_result((manifest,observations[:-1]))
    with pytest.raises(ValueError,match="wrong container"):
        validate_prior_pilot_result([manifest,observations])
