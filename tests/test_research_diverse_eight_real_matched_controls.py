"""Fully synthetic matched-control selection and lossless source denominators."""
import datetime as dt
import csv,io
import pytest
from research_backtest.diverse_eight_real_matched_controls import (
    eligible_controls,assign_pairs,aggregate,csv_bytes,MAX_DISTANCE,EMBARGO,SAFETY,GROUPS,HORIZONS,
)


def bars(n=620):
    start=dt.date(2020,1,1)
    out=[]
    for i in range(n):
        p=50+i*.004
        out.append(dict(date=(start+dt.timedelta(days=i)).isoformat(),
                        open=p,high=p*1.01,low=p*.99,close=p*1.002,
                        volume_shares=1_000_000,turnover_twd=50000000))
    return out


def event(stock,idx,**flags):
    b=stock["bars"];r=dict(stock_id="1101",event_day=b[idx]["date"],
         event_year=b[idx]["date"][:4],
         initial_source_qa_pass=True,strict_forward_action_qa_pass=True)
    from research_backtest.diverse_eight_real_matched_controls import PATTERNS
    r.update({p:False for p in PATTERNS});r.update(flags)
    r.update({"gross_unfilled_tplus1open_to_tplus"+str(h)+"close":0.03 for h in HORIZONS})
    return r


def stock():
    b=bars()
    return {"bars":b,"index":{r["date"]:i for i,r in enumerate(b)}}


def test_source_control_excludes_nearby_real_spikes_and_requires_red():
    b=bars()
    st={"bars":b,"evaluate_from":"2021-01-01",
        "event_indexes":{510},"raw_index":{r["date"]:i for i,r in enumerate(b)},
        "bad":set(),"action_indexes":set(),"action_dates":set()}
    choices=eligible_controls(st)
    indices={i for i,_ in choices}
    assert 510 not in indices and 520 not in indices
    assert 521 in indices
    assert all(abs(i-510)>EMBARGO for i in indices)


def test_exact_named_pattern_same_year_nearest_and_lossless_denominators():
    st=stock();i=510;e=event(st,i,low_base=True)
    options={"1101":[(490,{"low_base":True}),(520,{"low_base":False}),
                     (522,{"low_base":True}),(524,{"low_base":True})]}
    named=assign_pairs("low_base",[e],{"1101":st},options)[0]
    assert named["match_status"]=="MATCHED"
    assert named["reference_nonspike_day"]==st["bars"][522]["date"]
    assert named["observed_stock_bar_distance"]==12
    all_r=assign_pairs("ALL_EVENTS",[e],{"1101":st},options)[0]
    assert all_r["reference_nonspike_day"]==st["bars"][520]["date"]
    assert MAX_DISTANCE==63
    allrows=[]
    for g in GROUPS:
        allrows.extend(assign_pairs(g,[e],{"1101":st},options))
    s=aggregate(allrows)
    assert s["ALL_EVENTS"]["source_signal_count"]==1
    assert s["low_base"]["source_signal_count"]==1
    assert s["spring_reclaim"]["source_signal_count"]==0
    assert s["low_base"]["3"]["mean_spike_minus_control_pp"] is not None
    assert len(list(csv.DictReader(io.StringIO(csv_bytes(allrows).decode()))))==len(allrows)


def test_quality_failed_and_unmatched_volume_events_are_not_dropped():
    st=stock()
    e1=event(st,510);e2=event(st,511)
    e2["initial_source_qa_pass"]=False
    e2["strict_forward_action_qa_pass"]=False
    e3=event(st,512)
    e3["strict_forward_action_qa_pass"]=False
    e4=event(st,513)
    options={"1101":[]}
    rows=assign_pairs("ALL_EVENTS",[e1,e2,e3,e4],{"1101":st},options)
    assert [r["match_status"] for r in rows]==[
       "NOT_MATCHED","SOURCE_QUALITY_EXCLUDED","FORWARD_ACTION_OR_CENSOR","NOT_MATCHED"]
    data=aggregate(rows)
    assert data["ALL_EVENTS"]["source_signal_count"]==4
    assert data["ALL_EVENTS"]["source_initial_qa_pass"]==3
    assert data["ALL_EVENTS"]["source_strict_qa_pass"]==2
    assert data["ALL_EVENTS"]["no_suitable_control"]==2
    assert data["ALL_EVENTS"]["forward_action_or_censored"]==1


def test_control_cannot_be_reused_twice_within_same_group():
    st=stock()
    s=[event(st,510),event(st,511)]
    choices={"1101":[(526,{})]}
    got=assign_pairs("ALL_EVENTS",s,{"1101":st},choices)
    assert [r["match_status"] for r in got]==["MATCHED","NOT_MATCHED"]


def test_prior_quality_expost_status_not_trade_approval():
    assert len(GROUPS)==8
    assert "causal_volume_effect_verified" in SAFETY
    assert "investable_net_pnl_verified" in SAFETY
    assert "historic_same_issuer_verified" in SAFETY
