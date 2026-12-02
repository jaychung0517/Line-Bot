import numpy as np
import pandas as pd

from research_index.strategies import mix_monthly, switch, trend_filter


def frame(closes):
    d = pd.bdate_range("2020-01-01", periods=len(closes)).strftime("%Y-%m-%d")
    return pd.DataFrame({"date": d, "taiex_close": np.asarray(closes, float)})


def test_switch_enters_on_drop_and_exits_above_ema20():
    c = np.r_[np.full(80, 100.0), np.linspace(100, 90, 10), np.full(5, 90.0), np.linspace(90, 110, 15)]
    t, tr = switch(frame(c), trigger=("ret20", -5), frac=0.5, exit="ema20")
    first = int(np.argmax(t["w_l2"].to_numpy() > 0))
    assert c[first] / c[first - 20] - 1 <= -0.05 and tr[first]
    assert np.isclose(t.loc[first, "w_50"], 0.5) and np.isclose(t.loc[first, "w_l2"], 0.5)
    back = first + int(np.argmax(t["w_l2"].to_numpy()[first:] == 0))
    ema20 = pd.Series(c).ewm(span=20, adjust=False).mean()
    assert c[back] > ema20[back] and tr[back]


def test_switch_protection_exit_after_further_10pct_drop():
    c = np.r_[np.full(80, 100.0), np.linspace(100, 94, 5), np.linspace(94, 80, 10), np.full(10, 80.0)]
    t, tr = switch(frame(c), trigger=("ret20", -5), frac=0.5, exit="ema60", protect=0.10)
    first = int(np.argmax(t["w_l2"].to_numpy() > 0))
    out = first + int(np.argmax(t["w_l2"].to_numpy()[first:] == 0))
    assert c[out] <= c[first] * 0.9
    assert (t["w_l2"].to_numpy()[out:] == 0).all()            # 條件持續成立期間不會馬上再進場


def test_switch_futures_variant_weights():
    c = np.r_[np.full(80, 100.0), np.linspace(100, 90, 10)]
    t, _ = switch(frame(c), trigger=("ret20", -5), frac=0.5, exit="ema20", vehicle="tx")
    k = int(np.argmax(t["w_tx"].to_numpy() > 0))
    assert np.allclose(t.loc[k, ["w_50", "w_cash", "w_tx", "w_l2"]].to_numpy(float), [0.5, 0.5, 1.0, 0.0])


def test_mix_monthly_trades_on_month_end():
    f = frame(np.full(70, 100.0))
    t, tr = mix_monthly(f, 0.3)
    ends = f["date"].str[:7] != f["date"].shift(-1).str[:7]
    assert (tr == ends.to_numpy()).all() and np.allclose(t["w_l2"], 0.3)


def test_trend_filter_switches_below_ema200():
    c = np.r_[np.linspace(90, 100, 250), np.full(10, 80.0)]
    t, tr = trend_filter(frame(c), below_w=0.0)
    assert t["w_50"].iloc[249] == 1.0 and t["w_50"].iloc[-1] == 0.0
    assert tr[250] and not tr[251:].any()


def test_switch_generic_ema_exit():
    from research_index.strategies import switch
    c = np.r_[np.full(300, 100.0), np.linspace(100, 80, 20), np.linspace(80, 120, 60)]
    t, tr = switch(frame(c), trigger=("ret20", -15), frac=1.0, exit="ema120", protect=0)
    w = t["w_l2"].to_numpy()
    first = int(np.argmax(w > 0))
    back = first + int(np.argmax(w[first:] == 0))
    ema120 = pd.Series(c).ewm(span=120, adjust=False).mean().to_numpy()
    assert c[back] > ema120[back] and c[back - 1] <= ema120[back - 1]


def test_trend_filter_band_reduces_whipsaw():
    c = np.r_[np.linspace(90, 100, 250), 100 + np.tile([-1.0, 1.0], 20)]
    _, tr0 = trend_filter(frame(c), below_w=0.0, ema=60, band=0.0)
    _, tr2 = trend_filter(frame(c), below_w=0.0, ema=60, band=0.02)
    assert tr2.sum() < tr0.sum()


def test_trend_lever_weights():
    from research_index.strategies import trend_lever
    c = np.r_[np.linspace(90, 100, 250), np.full(10, 80.0)]
    t, _ = trend_lever(frame(c), ema=200, lever=1.5, below="cash")
    assert np.allclose(t.loc[249, ["w_50", "w_l2", "w_cash"]].to_numpy(float), [0.5, 0.5, 0.0])
    assert np.allclose(t.loc[259, ["w_50", "w_l2", "w_cash"]].to_numpy(float), [0.0, 0.0, 1.0])
    t2, _ = trend_lever(frame(c), ema=200, lever=2.0, below="half")
    assert np.allclose(t2.loc[249, ["w_50", "w_l2"]].to_numpy(float), [0.0, 1.0])
    assert np.allclose(t2.loc[259, ["w_50", "w_cash"]].to_numpy(float), [0.5, 0.5])


def test_vol_trend_cash_below_ema():
    from research_index.strategies import vol_trend
    c = np.r_[np.linspace(90, 100, 250), np.full(30, 80.0)]
    t, _ = vol_trend(frame(c), ema=200, target=20)
    assert np.allclose(t.loc[279, ["w_50", "w_l2", "w_cash"]].to_numpy(float), [0.0, 0.0, 1.0])
