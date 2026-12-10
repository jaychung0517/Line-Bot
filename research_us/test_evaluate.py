import numpy as np
import pandas as pd

from research_us.evaluate import describe, half_half, hold, run
from research_us.signals import TW


def _curve(dates, eq):
    return pd.DataFrame({"date": dates, "equity": eq})


def test_half_half_uses_intersection_and_rebalances_yearly():
    a = _curve(["2019-12-30", "2020-01-02", "2020-12-31", "2021-01-04", "2021-01-05"], [1, 1, 1.1, 1.1, 1.1])
    b = _curve(["2020-01-02", "2020-12-31", "2021-01-04", "2021-01-05"], [1, 1, 1, 2])
    h = half_half(a, b, cost=0.0)
    assert h["date"].iloc[0] == "2020-01-02" and np.isclose(h["equity"].iloc[0], 1.0)
    assert np.isclose(h["equity"].iloc[1], 1.05)
    assert np.isclose(h["equity"].iloc[2], 1.05)              # 2021 第一個交易日收盤再平衡回 50:50
    assert np.isclose(h["equity"].iloc[3], 0.525 + 1.05)      # b 翻倍，只吃到一半


def _rets(n=400):
    rng = np.random.default_rng(3)
    d = pd.bdate_range("2019-01-01", periods=n).strftime("%Y-%m-%d")
    r = rng.normal(0.0005, 0.01, n)
    return pd.DataFrame({"date": d, "close": 100 * np.cumprod(1 + r), "r_1x": r, "r_2x": 2 * r, "r_3x": 3 * r,
                         "r_cash": 0.0})


def test_run_starts_at_start_with_target_weights():
    r = _rets()
    c = run(r, TW, 2, "2019-12-02")
    assert c["date"].iloc[0] == "2019-12-02" and c["equity"].iloc[0] == 1.0
    assert {"expo", "bottom_on", "w_1x", "w_2x", "turnover"} <= set(c.columns)
    assert np.isclose(c["w_1x"].iloc[0] + 2 * c["w_2x"].iloc[0], c["expo"].iloc[0])


def test_hold_tracks_asset():
    r = _rets()
    h = hold(r, "2x", "2019-01-02")
    assert np.isclose(h["equity"].iloc[-1], np.prod(1 + r["r_2x"].iloc[2:]))


def test_describe_periods_and_trades():
    r = _rets(n=800)
    c = run(r, TW, 2, "2019-06-03")
    d = describe(c)
    assert {"年化%", "最大回落%", "最長套牢天數", "最差年%", "年化÷回落", "每年調整次數"} <= set(d)
    assert np.isnan(d["2000–02"]) and np.isfinite(d["2020–21"])


def test_run_mix_1x3x():
    from research_us.signals import Params
    r = _rets(n=800)
    c = run(r, Params(use_i=False, bottom_lever=3.0, dd=5.0), 3, "2019-06-03", mix="1x3x")
    assert (c["w_2x"] == 0).all()
    assert (c["w_3x"] > 0).any() and (c["w_1x"] > 0).any()
