import numpy as np
import pandas as pd

from research_index.r8.eng8 import etf_w, run8
from research_index.r8.oos import overlay
from research_index.r8.optsim import black


def test_put_call_parity():
    for K in (90, 100, 115):
        assert abs(black(100, K, .1, .3, "C") - black(100, K, .1, .3, "P") - (100 - K)) < 1e-9


def test_black_expiry_and_limits():
    assert black(110, 100, 0, .3, "C") == 10 and black(110, 100, 0, .3, "P") == 0
    assert black(100, 100, .1, .3, "C") > black(100, 100, .1, .2, "C") > 0


def test_run8_buy_hold_no_cost():
    r = np.array([0, .01, -.02, .03])
    x = np.column_stack([r, 2 * r])
    out, turn = run8(np.zeros_like(x), x, np.zeros(4), etf_w(np.ones(4)), 0, "open1")
    np.testing.assert_allclose(out, r, atol=1e-12)
    assert turn.sum() == 0


def test_overlay_loss_capped_and_causal():
    g = np.random.default_rng(0)
    c = 100 * np.cumprod(1 + g.normal(0, .01, 300))
    d = pd.bdate_range("2001-01-01", periods=300).strftime("%Y-%m-%d").to_numpy(str)
    h = np.zeros(300, bool)
    h[100:104] = h[200:204] = True
    p, tr = overlay(d, c, h, .01)
    assert len(tr) == 2 and all(v >= -1.05 for _, v in tr)
    q, _ = overlay(d[:202], c[:202], h[:202], .01)
    np.testing.assert_allclose(p[:202], q)
