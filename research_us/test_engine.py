import numpy as np
import pandas as pd

from research_index.engine import Costs
from research_index.engine import simulate as tw_simulate
from research_us.engine import simulate

A = ("1x", "cash")


def _rets(n, r1=0.01, rc=0.0):
    d = pd.bdate_range("2020-01-01", periods=n).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "r_1x": r1, "r_cash": rc})


def test_t_plus_1_timing():
    r = _rets(6)
    w = pd.DataFrame({"w_1x": [0.0] * 6, "w_cash": [1.0] * 6})
    w.loc[2:, ["w_1x", "w_cash"]] = [1.0, 0.0]               # 第 2 天收盤決定全買
    tr = np.array([False, False, True, False, False, False])
    e = simulate(r, w, tr, A, cost=0.0)
    assert np.isclose(e["equity"].iloc[3], 1.0) and np.isclose(e["equity"].iloc[-1], 1.01 ** 2)
    assert np.isclose(e["w_1x"].iloc[3], 1.0)


def test_initial_weights_and_drift_without_rebalance():
    r = pd.DataFrame({"date": ["a", "b"], "r_1x": [0.0, 0.10], "r_cash": [0.0, 0.0]})
    w = pd.DataFrame({"w_1x": [0.5, 0.5], "w_cash": [0.5, 0.5]})
    e = simulate(r, w, np.array([False, False]), A, initial={"1x": 0.5, "cash": 0.5}, cost=0.0)
    assert np.isclose(e["equity"].iloc[1], 1.05) and np.isclose(e["w_1x"].iloc[1], 0.55 / 1.05)


def test_cost_charged_on_trade():
    r = _rets(3, r1=0.0)
    w = pd.DataFrame({"w_1x": [1.0] * 3, "w_cash": [0.0] * 3})
    e = simulate(r, w, np.array([True, False, False]), A)
    assert np.isclose(e["equity"].iloc[-1], 1 - 0.0005)


def test_matches_taiwan_engine():
    rng = np.random.default_rng(7)
    n = 60
    d = pd.bdate_range("2020-01-01", periods=n).strftime("%Y-%m-%d")
    r = pd.DataFrame({"date": d, "r_50": rng.normal(0, 0.01, n), "r_l2": rng.normal(0, 0.02, n),
                      "r_cash": 0.0001, "r_tx": 0.0, "tx_roll": False})
    w50 = rng.uniform(0, 1, n)
    wl2 = rng.uniform(0, 1, n) * (1 - w50)
    t = pd.DataFrame({"w_50": w50, "w_l2": wl2, "w_cash": 1 - w50 - wl2, "w_tx": 0.0})
    tr = rng.uniform(0, 1, n) < 0.3
    ref = tw_simulate(r, t, pd.Series(tr), initial={"w_50": 1.0}, costs=Costs(0.0, 0.0, 0.0))
    got = simulate(r, t[["w_50", "w_l2", "w_cash"]], tr, ("50", "l2", "cash"),
                   initial={"50": 1.0}, cost=0.0)
    assert np.allclose(got["equity"], ref["equity"], atol=1e-9, rtol=0)
