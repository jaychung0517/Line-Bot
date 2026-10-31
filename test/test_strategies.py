"""用 python -m pytest -q 執行；全為合成K棒，不能代替真實回測。"""
from dataclasses import replace
import pandas as pd

from crt_tbs import CRTConfig, detect_crt_tbs
from momentum_strategy import detect_momentum
from snapshot_store import load_snapshot, save_snapshot
from backtest_patterns import BacktestConfig, backtest


def bars(n=40):
    dates = pd.bdate_range("2026-08-03", periods=n)
    return pd.DataFrame({
        "Open": [100.] * n, "High": [101.] * n,
        "Low": [99.] * n, "Close": [100.] * n,
        "Volume": [2_000_000.] * n,
    }, index=dates)


def single():
    x = bars()
    x.loc[x.index[-2], ["Open", "High", "Low", "Close"]] = [110, 112, 101.5, 102]
    x.loc[x.index[-1], ["Open", "High", "Low", "Close"]] = [102, 104, 100.5, 103]
    return x


def five():
    x = bars()
    o = [110, 108, 106, 104, 102]
    h = [110.5, 108.5, 106.5, 104.5, 103]
    l = [107.5, 105.5, 103.5, 101.5, 100]
    c = [108, 106, 104, 102, 101]
    for i in range(5):
        x.loc[x.index[-6+i], ["Open", "High", "Low", "Close"]] = [o[i], h[i], l[i], c[i]]
    x.loc[x.index[-1], ["Open", "High", "Low", "Close"]] = [101, 103, 99.5, 102]
    return x


def momentum():
    x = bars(45)
    for i in range(len(x)-1):
        close = 65 + i*.2
        x.loc[x.index[i], ["Open", "High", "Low", "Close"]] = [close-0.1, close+0.6, close-0.6, close]
    x.loc[x.index[-1], ["Open", "High", "Low", "Close", "Volume"]] = [73.0, 76.5, 72.5, 76.0, 4_400_000]
    return x


def test_single_wick_sweep_reclaim():
    r=detect_crt_tbs(single(), "single")
    assert r["signal"] and r["crt_low"] == 101.5 and r["suggested_stop"] < 100.5


def test_single_without_sweep():
    x=single(); x.loc[x.index[-1], "Low"] = 102
    assert not detect_crt_tbs(x, "single")["signal"]


def test_single_without_reclaim():
    x=single(); x.loc[x.index[-1], ["Open", "High", "Close"]] = [100, 102, 101]
    assert not detect_crt_tbs(x, "single")["signal"]


def test_single_small_body_not_anchor():
    x=single(); x.loc[x.index[-2], ["Open", "High", "Low", "Close"]] = [103,104,101.5,102]
    assert not detect_crt_tbs(x, "single")["signal"]


def test_five_weekly_long_black():
    r=detect_crt_tbs(five(), "five")
    assert r["signal"] and r["crt_low"] == 100 and r["formation_start"] != r["signal_date"]


def test_five_range_is_not_decline():
    x=five(); x.loc[x.index[-6], ["Open", "High", "Low", "Close"]] = [102,110.5,101.5,102]
    assert not detect_crt_tbs(x, "five")["signal"]


def test_five_below_did_not_reclaim():
    x=five(); x.loc[x.index[-1], ["Open", "High", "Close"]] = [99,101,99.8]
    assert not detect_crt_tbs(x, "five")["signal"]


def test_deep_sweep_rejected():
    x=five(); x.loc[x.index[-1], "Low"] = 96
    assert not detect_crt_tbs(x, "five")["signal"]


def test_black_reclaim_permitted_by_user_rule():
    x=five(); x.loc[x.index[-1], ["Open", "High", "Close"]] = [103,103,101.8]
    assert detect_crt_tbs(x, "five")["signal"]
    strict=CRTConfig(require_green_reclaim=True)
    assert not detect_crt_tbs(x, "five", config=strict)["signal"]


def test_body_mode_optional():
    x=single()
    assert not detect_crt_tbs(x, "single", config=CRTConfig(tbs_mode="body"))["signal"]
    x.loc[x.index[-1], ["Open", "High", "Low", "Close"]] = [102,104,101,103]
    x.loc[x.index[-2], ["Open", "High", "Low", "Close"]] = [110,112,101.5,102]
    tail=pd.DataFrame({"Open":[101],"High":[102],"Low":[99],"Close":[100],"Volume":[2e6]},index=[x.index[-1]])
    x=x.iloc[:-1]
    x=pd.concat([x,tail])
    newer=pd.DataFrame({"Open":[101],"High":[104],"Low":[100.5],"Close":[103],"Volume":[2e6]},index=[x.index[-1]+pd.offsets.BDay(1)])
    x=pd.concat([x,newer])
    assert detect_crt_tbs(x,"single",config=CRTConfig(tbs_mode="body"))["signal"]


def test_momentum_positive():
    assert detect_momentum(momentum())["signal"]


def test_momentum_no_future_leak():
    x=momentum()
    assert not detect_momentum(x.iloc[:-1])["signal"]


def test_snapshot_only_confirmed(tmp_path):
    p=save_snapshot("2026-10-29","2026-10-29T15:20:00",[{"stock_code":"2330","strategy":"momentum"}],coverage=.95,total_universe=100,scanned=95,mode="confirmed",folder=str(tmp_path))
    assert p and load_snapshot(p)["records"][0]["stock_code"]=="2330"
    assert save_snapshot("2026-10-29","2026-10-29T15:21:00",[],coverage=.4,total_universe=100,scanned=40,mode="confirmed",folder=str(tmp_path)) is None
    assert save_snapshot("2026-10-29","2026-10-29T16:00:00",[],coverage=1,total_universe=100,scanned=100,mode="provisional",folder=str(tmp_path)) is None
    assert len(load_snapshot(p)["records"])==1


def test_snapshot_latest_same_day(tmp_path):
    kw=dict(trade_date="2026-10-29",coverage=.9,total_universe=100,scanned=90,mode="confirmed",folder=str(tmp_path))
    p=save_snapshot(run_at="2026-10-29T15:00:00",records=[{"stock_code":"2330","strategy":"crt_tbs_single"}],**kw)
    assert p
    save_snapshot(run_at="2026-10-29T15:30:00",records=[{"stock_code":"2317","strategy":"momentum"}],**kw)
    assert load_snapshot(p)["records"][0]["stock_code"]=="2317"


def test_backtest_empty_without_lookahead():
    assert backtest(single(), "crt_single", BacktestConfig(hold_days=5)).empty
