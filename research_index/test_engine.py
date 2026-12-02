import numpy as np
import pandas as pd

from research_index.engine import Costs, metrics, simulate

COST0 = Costs(fee=0.0, etf_tax=0.0, fut=0.0)


def rets(n=6, r50=0.01, rl2=0.02, rtx=0.005, rc=0.0):
    d = pd.bdate_range("2020-01-01", periods=n).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "r_50": r50, "r_l2": rl2, "r_tx": rtx, "r_cash": rc, "tx_roll": False})


def tgt(n, **w):
    base = {"w_50": 0.0, "w_l2": 0.0, "w_cash": 1.0, "w_tx": 0.0}
    base.update(w)
    return pd.DataFrame({k: [v] * n for k, v in base.items()})


def test_buy_and_hold_0050():
    r = rets()
    e = simulate(r, tgt(6, w_50=1.0, w_cash=0.0), initial={"w_50": 1.0}, costs=COST0)
    assert np.isclose(e["equity"].iloc[-1], 1.01 ** 5)   # 第 0 天是起始日，報酬從第 1 天起算


def test_trade_timing_t_plus_1_close():
    r = rets(n=6, r50=0.01, rc=0.0)
    t = tgt(6)                                   # 全現金
    t.loc[2:, ["w_50", "w_cash"]] = [1.0, 0.0]   # 第 2 天收盤決定全買 0050
    trade = pd.Series([False, False, True, False, False, False])
    e = simulate(r, t, trade=trade, costs=COST0)
    # 第 3 天收盤成交 → 第 4、5 天（索引 4、5）才吃到 0050 報酬
    assert np.isclose(e["equity"].iloc[3], 1.0) and np.isclose(e["equity"].iloc[-1], 1.01 ** 2)


def test_costs_on_switch():
    r = rets(n=4, r50=0.0)
    t = tgt(4, w_50=1.0, w_cash=0.0)
    t.loc[1:, ["w_50", "w_cash"]] = [0.0, 1.0]
    trade = pd.Series([False, True, False, False])
    e = simulate(r, t, trade=trade, initial={"w_50": 1.0}, costs=Costs(fee=0.001, etf_tax=0.001, fut=0.0))
    assert np.isclose(e["equity"].iloc[-1], 1 - 0.002)


def test_futures_exposure_plus_cash_interest():
    r = rets(n=3, rtx=0.01, rc=0.001)
    e = simulate(r, tgt(3, w_tx=1.0), initial={"w_cash": 1.0, "w_tx": 1.0}, costs=COST0)
    # 每日：現金利息 + 期貨名目 × 期貨報酬（名目隨期貨價漂移）
    eq, notional = 1.0, 1.0
    for _ in range(2):                                       # 第 0 天是起始日
        cash = eq * 1.001 + notional * 0.01
        notional *= 1.01
        eq = cash
    assert np.isclose(e["equity"].iloc[-1], eq)


def test_metrics_drawdown_and_cagr():
    d = pd.bdate_range("2020-01-01", periods=4).strftime("%Y-%m-%d")
    m = metrics(pd.DataFrame({"date": d, "equity": [1.0, 1.2, 0.9, 1.3]}))
    assert np.isclose(m["max_dd"], -25.0) and m["longest_dd_days"] == 1
