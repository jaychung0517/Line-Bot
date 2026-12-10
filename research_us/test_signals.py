import os

import numpy as np
import pandas as pd
import pytest

import index_strategy as ix
from research_us.signals import TW, Params, exposure, to_weights, trades


def _series(n=3000, seed=1):
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0004, 0.013, n)
    r[1200:1260] = -0.008                                 # 約 −40% 的崩跌再回升
    r[1260:1360] = 0.006
    return pd.bdate_range("2010-01-01", periods=n).strftime("%Y-%m-%d"), 10000 * np.cumprod(1 + r)


def test_tw_params_match_index_strategy():
    for seed in (1, 2, 3, 4):
        d, c = _series(seed=seed)
        st = ix.compute(d, c)
        e, on = exposure(c, TW, detail=True)
        assert np.array_equal(e, st["expo"].to_numpy())
        assert np.array_equal(on, (st["on"] & st["b"]).to_numpy())
        assert on.any()


@pytest.mark.skipif(not os.getenv("US_RAW"), reason="需要 US_RAW 原始資料目錄")
def test_tw_params_match_on_real_indices():
    from research_us.fetch import load_raw
    from research_us.series import build
    raw = load_raw(os.environ["US_RAW"])
    for k in ("SPX", "NDX"):
        df = build(raw, k)
        st = ix.compute(df["date"].tolist(), df["sig_close"].to_numpy())
        assert np.array_equal(exposure(df["sig_close"].to_numpy(), TW), st["expo"].to_numpy())


def test_to_weights_mapping():
    w = to_weights(np.array([1.5, 2.4, 0.0, 0.6]), 3)
    assert w.columns.tolist() == ["w_1x", "w_2x", "w_3x", "w_cash"]
    assert np.allclose(w.iloc[0], [0.5, 0.5, 0, 0])
    assert np.allclose(w.iloc[1], [0, 0.6, 0.4, 0])
    assert np.allclose(w.iloc[2], [0, 0, 0, 1])
    assert np.allclose(w.iloc[3], [0.6, 0, 0, 0.4])
    assert np.allclose(to_weights(np.array([1.5]), 2).iloc[0], [0.5, 0.5, 0, 0])
    with pytest.raises(ValueError):
        to_weights(np.array([2.5]), 2)


def test_b_only_and_b_i():
    d, c = _series()
    e = exposure(c, Params(use_i=False, use_bottom=False))
    assert set(np.unique(e)) <= {0.0, 1.0}
    e2 = exposure(c, Params(use_bottom=False))
    assert e2.max() <= 1.5 + 1e-12 and (e2 > 1).any()


def test_params_change_behavior():
    d, c = _series()
    assert not np.array_equal(exposure(c, TW), exposure(c, Params(ema_b=100)))
    assert exposure(c, Params(bottom_lever=3.0, cap=3.0)).max() == 3.0


def test_trades_flags_changes():
    assert trades(np.array([0, 0, 1, 1, 1.5])).tolist() == [False, False, True, False, True]


def test_to_weights_1x3x():
    from research_us.signals import to_weights_1x3x
    w = to_weights_1x3x(np.array([1.0, 2.0, 2.5, 3.0, 0.0, 0.5]))
    assert w.columns.tolist() == ["w_1x", "w_2x", "w_3x", "w_cash"]
    for i, exp in enumerate([(1, 0, 0, 0), (0.5, 0, 0.5, 0), (0.25, 0, 0.75, 0), (0, 0, 1, 0), (0, 0, 0, 1),
                             (0.5, 0, 0, 0.5)]):
        assert np.allclose(w.iloc[i], exp)
    with pytest.raises(ValueError):
        to_weights_1x3x(np.array([3.2]))


def test_b_out_exposure_holds_1x_in_corrections():
    d, c = _series()
    cash = exposure(c, Params(use_i=False, bottom_lever=3.0))
    one = exposure(c, Params(use_i=False, bottom_lever=3.0, b_out_expo=1.0))
    assert (cash == 0).any() and (one >= 1).all()
    assert np.array_equal(one[cash > 0], cash[cash > 0])


def test_no_b_bottom_ignores_trend():
    d, c = _series()
    e, on = exposure(c, Params(use_i=False, use_b=False, bottom_lever=2.0), detail=True)
    st = ix.compute(d, c)
    assert np.array_equal(on, st["on"].to_numpy())          # 底部期間不再要求 B 持有
    assert set(np.unique(e)) <= {1.0, 2.0} and (e == 2.0).any()
