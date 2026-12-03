import numpy as np
import pandas as pd

from research_index.strategies4 import b_lever_confirm, b_lever_momentum, b_lever_vol, exposure_of


def frame(closes):
    d = pd.bdate_range("2010-01-01", periods=len(closes)).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "taiex_close": np.asarray(closes, float)})


def calm_bull(n=400):
    return 100 * np.cumprod(np.full(n, 1.001) + np.random.default_rng(0).normal(0, 0.003, n))


def test_confirm_leverage_after_n_days_and_low_vol():
    c = calm_bull()
    t, tr = b_lever_confirm(frame(c), n_days=20, vol_cap=18, lever=2.0)
    e = exposure_of(t)
    assert np.isclose(e[-1], 2.0)
    t2, _ = b_lever_confirm(frame(c), n_days=20, vol_cap=1, lever=2.0)    # 波動門檻極低 → 不加槓桿
    assert np.isclose(exposure_of(t2)[-1], 1.0)


def test_b_exit_goes_to_cash():
    c = np.r_[calm_bull(), np.full(30, calm_bull()[-1] * 0.85)]
    for fn, kw in ((b_lever_confirm, {}), (b_lever_vol, {}), (b_lever_momentum, {})):
        t, _ = fn(frame(c), **kw)
        assert np.isclose(exposure_of(t)[-1], 0.0)


def test_vol_lever_between_one_and_cap():
    t, _ = b_lever_vol(frame(calm_bull()), target=25, cap=1.5)
    e = exposure_of(t)
    assert e.max() <= 1.5 + 1e-9 and np.isclose(e[-1], 1.5)


def test_momentum_exits_when_60d_return_negative():
    up = 100 * np.cumprod(np.full(300, 1.002))
    flat_down = up[-1] * np.cumprod(np.full(70, 0.9995))                 # 緩跌：仍在均線附近但 60 日報酬轉負
    t, _ = b_lever_momentum(frame(np.r_[up, flat_down]), min_ret=5, lever=2.0)
    e = exposure_of(t)
    assert np.isclose(e[299], 2.0) and e[-1] <= 1.0 + 1e-9
