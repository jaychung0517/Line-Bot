import numpy as np
import pandas as pd

from research_index.strategies3 import (event_vol_trend, lever_episodes, regime_ladder, realized_vol,
                                        weights_from_exposure)


def frame(closes):
    d = pd.bdate_range("2010-01-01", periods=len(closes)).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "taiex_close": np.asarray(closes, float)})


def test_weights_from_exposure_l2_and_tx():
    assert np.allclose(weights_from_exposure(0.6, "l2"), [0.6, 0.0, 0.4, 0.0])
    assert np.allclose(weights_from_exposure(1.5, "l2"), [0.5, 0.5, 0.0, 0.0])
    w = weights_from_exposure(1.5, "tx")                   # 0050 0.5＋現金 0.5（保證金）＋期貨名目 1.0 → 曝險 1.5
    assert np.allclose(w, [0.5, 0.0, 0.5, 1.0]) and np.isclose(w[0] + w[3], 1.5)


def test_realized_vol_kinds():
    r = np.random.default_rng(0).normal(0, 0.01, 400)
    c = 100 * np.cumprod(1 + r)
    for k in ("20d", "60d", "ewma"):
        v = realized_vol(pd.Series(c), k)
        assert 10 < v.iloc[-1] < 22                        # 日波動 1% ≈ 年化 16%


def test_event_vol_trend_trades_only_on_threshold_or_flip():
    rng = np.random.default_rng(1)
    c = np.r_[100 * np.cumprod(1 + 0.001 + rng.normal(0, 0.006, 300)), np.full(5, 1.0)]
    c[-5:] = c[-6] * 0.8                                   # 最後跌破均線
    t, tr = event_vol_trend(frame(c), ema=120, band=0.0, target=20, vol_kind="20d", thresh=0.3)
    e = (t["w_50"] + 2 * t["w_l2"] + t["w_tx"]).to_numpy()  # 曝險倍數
    changes = np.flatnonzero(tr)
    assert len(changes) < 30                               # 不是每天或每 5 天都調
    assert np.allclose(t.iloc[-1][["w_50", "w_l2", "w_cash"]].to_numpy(float), [0, 0, 1])
    for k in changes:
        before, after = e[k - 1], e[k]
        assert abs(after - before) >= 0.3 - 1e-9 or before == 0 or after == 0   # 門檻或站上／跌破均線


def test_regime_ladder_states_and_hysteresis():
    calm = 100 * np.cumprod(np.full(300, 1.002))           # 上升且幾乎沒有波動 → 低波動最高槓桿
    t, tr = regime_ladder(frame(calm), ema=60, band=0.0, lo=15, hi=25, max_lev=2.0, below=0.0)
    assert np.allclose(t.iloc[-1][["w_50", "w_l2"]].to_numpy(float), [0.0, 1.0])
    assert tr.sum() <= 2


def test_lever_episode_failure_rate():
    d = pd.bdate_range("2020-01-01", periods=8).strftime("%Y-%m-%d")
    c = pd.DataFrame({"date": d, "equity": [1, 1, 1.1, 1.2, 1.2, 1.1, 1.0, 1.0],
                      "w_l2": [0, 0.5, 0.5, 0, 0.5, 0.5, 0, 0], "w_tx": 0.0})
    ep = lever_episodes(c)
    assert len(ep) == 2 and np.isclose(ep["ret"].iloc[0], 0.2) and ep["ret"].iloc[1] < 0
