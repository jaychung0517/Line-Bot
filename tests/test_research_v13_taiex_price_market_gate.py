"""No-network, pure synthetic tests of source-first TAIEX market EMA gate."""
import hashlib
import json
import pandas as pd
import pytest
from research_backtest import v13_taiex_price_market_gate as m


def fixture_market():
    d=pd.date_range("2025-01-02",periods=45,freq="B")
    dates=d.strftime("%Y-%m-%d")
    closes=[100+i*2.0 for i in range(45)]
    cand=pd.DataFrame({"date":dates,"taiex_1330_close_candidate":closes})
    off=pd.DataFrame({"date":dates,"official_spot_close":closes,
                      "source_id":["TWSE_FACTBOOK_2025"]*45})
    meta={"independent_provider":"TWSE_OFFICIAL_OR_AUTHORIZED_EXPORT",
          "official_original_bytes_sha256":"a"*64,
          "manually_verified_rights_and_source":True,
          "official_calendar_independently_verified":True}
    return cand,off,meta


def accept(c,o,meta,days=45):
    return m.accepted_market_daily(c,o,meta,"a"*64,expected_days=days)


def test_all_days_official_crosscheck_then_same_run_signal():
    c,o,meta=fixture_market()
    market=accept(c,o,meta)
    assert len(market)==45 and market["abs_diff"].max()==0
    assert market["market_gt_ema20"].iloc[-1]
    sims=pd.DataFrame([
        {"date":c.date.iloc[30],"code":"2330","mode":"E0_EMA5","status":"EXIT_SIMULATED","net_R":1.0},
        {"date":c.date.iloc[32],"code":"2454","mode":"E0_EMA5","status":"NO_ENTRY","net_R":None},
    ])
    out=m.filter_exploratory_completed_only(market,sims)
    r=out.query("mode=='E0_EMA5' and year=='ALL' and filter=='GT_EMA5'").iloc[0]
    assert r["candidate_signal_count"]==2
    assert r["exited_count"]==1
    assert r["no_entry_count"]==1
    assert r["completed_only_mean_net_R"]==1.0
    assert r["portfolio_cash_PnL_verified"]==False


def test_missing_day_extra_day_disagreement_fail_closed():
    c,o,meta=fixture_market()
    with pytest.raises(ValueError,match="calendar mismatch"):
        accept(c,o.iloc[:-1],meta)
    o2=o.copy()
    o2.loc[2,"official_spot_close"]+=1.0
    with pytest.raises(ValueError,match="Official spot close mismatch"):
        accept(c,o2,meta)
    meta2={**meta,"official_calendar_independently_verified":False}
    with pytest.raises(ValueError,match="unverified"):
        accept(c,o,meta2)


def test_unlicensed_or_modified_source_cannot_trigger_backtest():
    c,o,meta=fixture_market()
    with pytest.raises(ValueError,match="rights"):
        accept(c,o,{**meta,"manually_verified_rights_and_source":False})
    with pytest.raises(ValueError,match="SHA mismatch"):
        m.accepted_market_daily(c,o,meta,"b"*64,expected_days=45)


def test_no_future_market_data_in_signal_T_close():
    c,o,meta=fixture_market()
    a=accept(c,o,meta)
    now=a.loc[a.date==c.date.iloc[30],["ema5","ema10","ema20","market_gt_ema5","market_gt_ema10","market_gt_ema20"]].iloc[0]
    newer=c.copy();newer.loc[31:,"taiex_1330_close_candidate"]=100000
    after=o.copy();after.loc[31:,"official_spot_close"]=100000
    b=accept(newer,after,meta)
    other=b.loc[b.date==c.date.iloc[30],["ema5","ema10","ema20","market_gt_ema5","market_gt_ema10","market_gt_ema20"]].iloc[0]
    assert now.equals(other)


def test_extra_mode_and_duplicate_code_date_fail():
    c,o,meta=fixture_market()
    market=accept(c,o,meta)
    sims=pd.DataFrame([
        {"date":c.date.iloc[30],"code":"2330","mode":"E0_EMA5","status":"EXIT_SIMULATED","net_R":-0.2},
    ])
    with pytest.raises(ValueError,match="Duplicate"):
        m.filter_exploratory_completed_only(market,pd.concat([sims,sims]))
    with pytest.raises(ValueError,match="Unknown exit mode"):
        m.filter_exploratory_completed_only(market,sims.assign(mode="E5_FAKE"))
    with pytest.raises(ValueError,match="R placed"):
        m.filter_exploratory_completed_only(market,sims.assign(status="RIGHT_CENSORED"))


def test_t_plus_one_not_use_future_date_and_exact_model_set():
    assert len(m.MAIN_MODES)==9
    assert len(m.CONTROLS)==2
    assert "E4_NONE" in m.MAIN_MODES
    assert set(m.MAIN_MODES).isdisjoint(set(m.CONTROLS))
