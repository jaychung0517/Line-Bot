import numpy as np
import pandas as pd

from research_index.engine import Costs
from research_index.margin import MarginTerms, simulate_margin
from research_index.strategies5 import bottom_episodes, m1_plan, m2_plan

ZERO = Costs(fee=0.0, etf_tax=0.0, fut=0.0)


def rets(r50, rl2):
    n = len(r50)
    d = pd.bdate_range("2010-01-01", periods=n).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "r_50": r50, "r_l2": rl2, "r_cash": 0.0, "r_tx": 0.0, "tx_roll": False})


def test_margin_exposure_and_interest():
    n = 6
    r = rets(np.r_[0, np.full(n - 1, 0.01)], np.r_[0, np.full(n - 1, 0.02)])
    plan = pd.DataFrame({"base": 1.0, "y": [0.5] * n})
    tr = np.r_[True, np.zeros(n - 1, bool)]
    c = simulate_margin(r, plan, tr, terms=MarginTerms(rate=0.0), costs=ZERO)
    assert np.isclose(c["w_50"].iloc[1], 0.8) and np.isclose(c["w_l2"].iloc[1], 0.5)
    assert np.isclose(c["loan"].iloc[1], 0.3)
    # 第 2 日起：0.8×1% ＋ 0.5×2% ＝ 1.8%（曝險 1.8 倍）
    assert np.isclose(c["equity"].iloc[2] / c["equity"].iloc[1] - 1, 0.018, atol=1e-9)
    c2 = simulate_margin(r, plan, tr, terms=MarginTerms(rate=0.252), costs=ZERO)
    assert c2["equity"].iloc[-1] < c["equity"].iloc[-1]


def test_liquidation_when_l2_crashes():
    r = rets(np.r_[0, 0, -0.12, 0, 0, 0, 0], np.r_[0, 0, -0.24, 0, 0, 0, 0])
    plan = pd.DataFrame({"base": 1.0, "y": [1.0] * 7})
    tr = np.r_[True, np.zeros(6, bool)]
    c = simulate_margin(r, plan, tr, policy="liquidate", costs=ZERO, terms=MarginTerms(rate=0.0))
    assert c.attrs["calls"] == 1 and c.attrs["liquidations"] == 1
    assert np.isclose(c["w_l2"].iloc[-1], 0.0) and np.isclose(c["loan"].iloc[-1], 0.0)
    assert np.isclose(c["w_50"].iloc[-1], 1.0)
    t = simulate_margin(r, plan, tr, policy="topup", costs=ZERO, terms=MarginTerms(rate=0.0))
    assert t.attrs["liquidations"] == 0 and t["w_l2"].iloc[-1] > 0
    assert np.isclose(t["w_l2"].iloc[-1] * 0.6, t["loan"].iloc[-1])      # 補到初始維持率 166.7%


def frame(c):
    d = pd.bdate_range("2010-01-01", periods=len(c)).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "taiex_close": np.asarray(c, float)})


def test_bottom_episode_enters_after_confirmation_and_exits_at_prior_high():
    up = np.linspace(100, 120, 260)
    down = np.linspace(120, 90, 40)             # 跌 25%
    rec = np.linspace(90, 125, 80)
    on = bottom_episodes(frame(np.r_[up, down, rec]), "dd", 20)
    assert not on[:300].any()                    # 下跌途中不進場
    assert on[300:].any()
    first = 300 + np.argmax(on[300:])
    assert not on[-1]                            # 回到前高後出場
    assert np.r_[up, down, rec][first] < 120


def test_plans_shapes():
    c = np.r_[np.linspace(100, 120, 260), np.linspace(120, 90, 40), np.linspace(90, 125, 80)]
    p, tr = m1_plan(frame(c), "dd", 20, 0.5)
    assert set(np.unique(p["y"])) <= {0.0, 0.5} and tr.sum() >= 2
    p2, _ = m2_plan(frame(100 * np.cumprod(np.full(400, 1.001))), 20, 2.0)
    assert p2["y"].max() <= (2.0 - 1) / 1.6 + 1e-9


def test_m3_exits_with_b():
    from research_index.strategies5 import m3_plan
    c = np.r_[np.linspace(100, 120, 260), np.linspace(120, 90, 40), np.linspace(90, 112, 60), np.full(40, 95.0)]
    p, _ = m3_plan(frame(c), "dd", 20, 0.5)
    assert p["y"].iloc[330:360].max() > 0          # 反彈途中融資加碼
    assert p["y"].iloc[-1] == 0 and p["base"].iloc[-1] == 0   # 跌破 EMA60 超過 2% → B 出場，融資一起出場
