import numpy as np
import pandas as pd

from research_index.engine import Costs
from research_index.margin import MarginTerms, simulate_margin
from research_index.strategies6 import combined_exposure, combined_margin_cash, combined_switch


def frame(c):
    d = pd.bdate_range("2010-01-01", periods=len(c)).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "taiex_close": np.asarray(c, float)})


def crash_rebound():
    return np.r_[np.linspace(100, 120, 260), np.linspace(120, 85, 40), np.linspace(85, 118, 120)]


def test_combined_uses_bottom_lever_and_never_exceeds():
    e = combined_exposure(frame(crash_rebound()), kind="dd", x=25, bottom_lever=1.8)
    assert np.isclose(e.max(), 1.8) and e.min() >= 0


def test_switch_and_margin_cash_same_position():
    f = frame(crash_rebound())
    t, _ = combined_switch(f, kind="dd", x=25, bottom_lever=1.8)
    p, tr = combined_margin_cash(f, kind="dd", x=25, bottom_lever=1.8)
    i = int(np.argmax(t["w_l2"].to_numpy()))
    assert np.isclose(t["w_50"][i], 0.2) and np.isclose(t["w_l2"][i], 0.8)
    assert np.isclose(p["base"][i] - 0.4 * p["y"][i], 0.2) and np.isclose(p["y"][i], 0.8)
    assert np.isclose(1 - p["base"][i], 0.48)                # 省下的本金 0.6 × 0.8 留現金


def test_topup_uses_cash_first():
    n = 7
    d = pd.bdate_range("2010-01-01", periods=n).strftime("%Y-%m-%d")
    r = pd.DataFrame({"date": d, "r_50": 0.0, "r_l2": np.r_[0, 0, -0.24, 0, 0, 0, 0], "r_cash": 0.0, "r_tx": 0.0,
                      "tx_roll": False})
    plan = pd.DataFrame({"base": 0.7, "y": [0.5] * n})
    c = simulate_margin(r, plan, np.r_[True, np.zeros(n - 1, bool)], policy="topup",
                        costs=Costs(0, 0, 0), terms=MarginTerms(rate=0.0))
    assert c.attrs["liquidations"] == 0 and np.isclose(c["w_50"].iloc[-1] * c["equity"].iloc[-1], 0.5)


def test_equal_value_margin_position():
    from research_index.strategies6 import combined_margin
    f = frame(crash_rebound())
    p, _ = combined_margin(f, y_bottom=1 / 1.4, kind="dd", x=25)
    i = int(np.argmax(p["y"].to_numpy()))
    assert np.isclose(p["base"][i] - 0.4 * p["y"][i], p["y"][i])     # 0050 市值 ＝ 正 2 市值
