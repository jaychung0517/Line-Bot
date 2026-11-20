"""Offline synthetic QA for matched percentage-only V1.3 posthoc comparisons."""
import copy
import pandas as pd
import pytest

from research_backtest import v13_same_date_matched_pct_comparison as m


def event(day, code, *, pct=None, status="EXIT_SIMULATED", above=True,
          volume=2.5, a=False, b=False, market_a=True, market_b=False):
    row={
        "date":day,"code":code,"status":status,
        "netpct":pct,
        "EMA20_distance_pct":1.0 if above else -1.0,
        "volume_ratio":volume,
        "market_ema20_gt_plus1pct":market_a,
        "market_gt_ema5":market_b,
    }
    for f in m.CANDIDATE_SPECS["A"]["features"]:
        row[f] = a
    for f in m.CANDIDATE_SPECS["B"]["features"]:
        row[f] = b
    # Both candidate families share this flag. Do not overwrite A=True
    # when populating B=False in a synthetic mixed-family test.
    row["pre_low_base_120"] = a or b
    return row


def small_data():
    return pd.DataFrame([
        event("2023-01-03","1101",pct=3.0,a=True),
        event("2023-01-03","1102",pct=5.0,a=True),
        event("2023-01-03","1103",pct=-1.0,a=False),
        event("2023-01-03","1104",pct=1.0,a=False),
        event("2023-01-03","1105",pct=None,status="RIGHT_CENSORED",a=True),
        event("2023-01-04","1106",pct=5.0,a=True),
        event("2023-01-04","1107",pct=2.0,a=False),
        # B benchmark: same date, below EMA, volume 3-5x.
        event("2024-01-02","2201",pct=4.0,above=False,volume=3.4,b=True,market_b=True),
        event("2024-01-02","2202",pct=-2.0,above=False,volume=3.4,b=False,market_b=True),
        # B closed but NO same-day completed peer.
        event("2024-01-03","2203",pct=5.0,above=False,volume=3.4,b=True,market_b=True),
        event("2024-01-03","2204",pct=None,status="NO_ENTRY",above=False,volume=3.4,b=False,market_b=True),
    ])


def test_candidate_A_same_date_matched_controls_excluding_treatment_and_unclosed():
    frame=small_data()
    r, pairs=m.compare_to_samedate_controls(frame,"A",bootstrap_n=200)
    assert r["signals"]==4
    assert r["completed"]==3
    assert r["unclosed_not_zero"]==1
    assert r["matched_completed"]==3
    assert r["matched_delta_pctpt"]==pytest.approx((3-0+5-0+5-2)/3)
    assert r["matched_days"]==2
    assert r["confirmed_profitable_longterm_strategy"] is False
    assert r["not_randomized_not_independent_OOS"]
    assert len(r["matched_delta_date_cluster_bootstrap_ci95"])==2
    assert len(pairs)==3
    assert pairs["peer_n"].iloc[0]==2


def test_candidate_B_unmatched_completed_is_not_zero_filled_or_hidden():
    r, pairs=m.compare_to_samedate_controls(small_data(),"B",bootstrap_n=200)
    assert r["signals"]==2
    assert r["completed"]==2
    assert r["matched_completed"]==1
    assert r["unmatched_completed"]==1
    assert r["matched_delta_pctpt"]==pytest.approx(6.0)
    assert r["annual_descriptive_only"][0]["year"]=="2024"
    assert len(pairs)==1


def test_uncompleted_pct_must_remain_null():
    frame=small_data()
    frame.loc[frame.code.eq("1105"),"netpct"]=0.0
    with pytest.raises(ValueError, match="MUST be null"):
        m.compare_to_samedate_controls(frame,"A",bootstrap_n=200)


def test_duplicate_signal_identity_is_refused():
    frame=small_data()
    frame=pd.concat([frame,frame.iloc[:1]],ignore_index=True)
    with pytest.raises(ValueError, match="Duplicated"):
        m.compare_to_samedate_controls(frame,"A",bootstrap_n=200)


def test_no_R_ranking_input_and_completed_pct_required():
    frame=small_data()
    frame["net_R"]=1_000_000
    with pytest.raises(ValueError, match="prohibited"):
        m.compare_to_samedate_controls(frame,"A",bootstrap_n=200)
    frame=small_data()
    frame.loc[frame.code.eq("1101"),"netpct"]=None
    with pytest.raises(ValueError, match="finite"):
        m.compare_to_samedate_controls(frame,"A",bootstrap_n=200)


def test_unknown_market_or_feature_is_not_true_and_date_window_is_frozen():
    frame=small_data()
    frame.loc[frame.code.eq("1101"),"market_ema20_gt_plus1pct"]=None
    r,_=m.compare_to_samedate_controls(frame,"A",bootstrap_n=200)
    assert r["signals"]==3
    frame=small_data()
    frame.loc[frame.code.eq("1101"),"date"]="2026-11-20"
    with pytest.raises(ValueError,match="NOT the newer"):
        m.compare_to_samedate_controls(frame,"A",bootstrap_n=200)


def test_bootstrap_deterministic_seed_with_whole_day_resampling():
    r1,_=m.compare_to_samedate_controls(small_data(),"A",bootstrap_n=200)
    r2,_=m.compare_to_samedate_controls(small_data(),"A",bootstrap_n=200)
    assert r1["matched_delta_date_cluster_bootstrap_ci95"]==r2["matched_delta_date_cluster_bootstrap_ci95"]
