"""第七輪測試（不需要外部資料）：python -m pytest research_index/r7"""
import numpy as np
import pandas as pd
import pytest

import index_strategy
from research_index.engine import simulate
from research_index.r7.core import BUY, ISFUT, SELL, run, segments, sim, stats, walk_forward, weights, Data
from research_index.r7.sig import baseline
from research_index.r7.strategies7 import shock, shock_vote, tom_days, tom_overlay, versions


def path(n=1800, seed=0):
    g = np.random.default_rng(seed)
    v = np.where((np.arange(n) // 300) % 2, 0.02, 0.009)
    return 5000 * np.exp(np.cumsum(g.normal(0.0003, 1, n) * v))


def data(n=1800, seed=0):
    g = np.random.default_rng(seed + 9)
    c = path(n, seed)
    on, idd = g.normal(0, .006, (n, 5)), g.normal(0, .008, (n, 5))
    d = pd.bdate_range("2003-01-01", periods=n).strftime("%Y-%m-%d").to_numpy(str)
    return Data(d, c, on, idd, np.full(n, .01 / 252), np.arange(n) % 21 == 0, 0)


@pytest.mark.parametrize("seed", range(4))
def test_baseline_equals_live_module(seed):
    c = path(seed=seed)
    st = index_strategy.compute([str(i) for i in range(len(c))], c)
    assert np.allclose(st["expo"], baseline(c))


def test_engine_matches_round1_engine():
    D = data()
    e = baseline(D.c)
    W = weights(e)
    W[:, 4] = np.where(e == 1, .3, 0)
    tot = (1 + D.Ron) * (1 + D.Rid) - 1
    ret = pd.DataFrame({"date": D.date, "r_50": tot[:, 0], "r_l2": tot[:, 1], "r_tx": tot[:, 4], "r_cash": D.rcash, "tx_roll": D.roll})
    t = pd.DataFrame({"w_50": W[:, 0], "w_l2": W[:, 1], "w_cash": 1 - W[:, 0] - W[:, 1], "w_tx": W[:, 4]})
    tr = np.r_[False, np.abs(np.diff(W, axis=0)).sum(1) > 1e-12]
    old = simulate(ret, t, pd.Series(tr), initial={"w_50": 1.0})
    r, _ = run(D, W)
    assert np.allclose(np.cumprod(1 + r), old["equity"], rtol=1e-6)     # 隔夜／日盤拆開後期貨損益不計息差，只有極小差異


def test_fill_timing():
    n = 6
    Ron, Rid = np.zeros((n, 5)), np.zeros((n, 5))
    Ron[3, 0], Rid[3, 0] = .10, .05           # 第 3 日：隔夜 +10%、日盤 +5%
    W = np.zeros((n, 5))
    W[2:, 0] = 1                               # 第 2 日收盤決定買進
    tr = np.array([0, 0, 1, 0, 0, 0], bool)
    a = (Ron, Rid, np.zeros(n), W, tr, np.zeros(n, bool), np.zeros(5), np.zeros(5), ISFUT, np.zeros(5))
    assert sim(*a, 0)[0][-1] == pytest.approx(1.0)
    assert sim(*a, 1)[0][-1] == pytest.approx(1.05)
    assert sim(*a, 2)[0][-1] == pytest.approx(1.10 * 1.05)


def test_no_lookahead():
    c = path()
    full = versions(c)
    for cut in (900, 1300, 1799):
        part = versions(c[:cut])
        for k in full:
            assert np.allclose(full[k][0][:cut], part[k][0]), k
            assert (full[k][2][:cut] == part[k][2]).all(), k


def test_shock_rule():
    c = np.r_[100 * np.exp(np.cumsum(np.tile([.004, -.003], 100))), 0, 0, 0]
    c[-3] = c[-4] * .95                       # 單日 −5%：警報
    c[-2] = c[-3] * 1.001                     # 仍在 EMA20 之下：維持
    c[-1] = c[-4] * 1.01                      # 站回 EMA20：解除
    s = shock(c)
    assert not s[:-3].any() and s[-3] and s[-2] and not s[-1]
    assert shock_vote(c)[-3]


def test_tom_window_and_cost():
    d = pd.bdate_range("2024-01-01", "2024-03-29").strftime("%Y-%m-%d")
    w = tom_days(d)
    assert [x for x in np.array(d)[w] if x[:7] == "2024-02"] == ["2024-02-01", "2024-02-02", "2024-02-05", "2024-02-29"]
    r = np.zeros(len(d))
    o = tom_overlay(w, np.ones(len(d), bool), 0.5, r, cost=.001)
    k = np.flatnonzero(np.array(d) == "2024-01-31")[0]
    assert o[k] == pytest.approx(-.0005) and o[k + 4] == pytest.approx(-.0005) and (o[k + 1:k + 4] == 0).all()
    off = np.ones(len(d), bool)
    off[k - 2] = False                        # 前兩日閘門關 → 視窗第一天不進場
    assert tom_overlay(w, off, 1.0, r + .01, cost=0)[k] == 0


def test_metrics_and_walk_forward():
    r = np.array([.1, -.05, .1, -.05])
    s = stats(r, np.array(["2020-01-02", "2020-01-03", "2020-02-03", "2020-02-04"]), expo_eff=np.array([1, 1, 0, 1.]))
    assert s["pf_d"] == pytest.approx(2.0)
    assert s["mdd"] == pytest.approx(-5)
    assert (segments(np.array([1, 0, 0, 2, 2.])) == [1, -1, -1, 2, 2]).all()
    dt = np.array([f"{y}-01-{d:02d}" for y in range(2000, 2008) for d in range(1, 21)])
    good, bad = np.tile([.01, -.004], 80), np.tile([.001, -.004], 80)
    wf, p = walk_forward(np.column_stack([bad, good]), dt)
    assert all(k == 1 for _, k in p) and len(wf) == 40


def test_near_overnight_same_contract(tmp_path):
    import json as _j
    from research_index.r7.core import near_overnight
    rows = [("d1", "202601", 100, 100), ("d1", "202602", 90, 90), ("d2", "202602", 99, 99)]
    (tmp_path / "TaiwanFuturesDaily_TX.json").write_text(_j.dumps({"data": [
        dict(date=d, contract_date=c, open=o, close=k, volume=1, trading_session="position") for d, c, o, k in rows]}))
    r = near_overnight(tmp_path, ["d1", "d2"])
    assert np.isnan(r[0]) and abs(r[1] - 0.1) < 1e-12
