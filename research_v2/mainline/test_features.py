import numpy as np
import pandas as pd

from research_v2.mainline.conftest_helpers import bars
from research_v2.mainline.events import prepare_panel
from research_v2.qa_rules import tick_of
from research_v2.mainline.features import market_features, pit_adjusted, stock_features

FEATS_T = ["dev_ema20_t", "dev_ema21_t", "dev_ema23_t", "ema20_slope5_t", "pos252_t", "t_ret", "t_body_ratio",
           "t_close_pos", "dev_ema20_tm1", "ema20_slope5_tm1", "pos252_tm1", "low_base", "spring_reclaim",
           "bullish_fvg", "prior_20d_breakout", "prior_52w_breakout", "breakout_momentum",
           "support_resistance_flip", "ath", "pattern_none"]


def walk(n=600, seed=1):
    r = np.random.default_rng(seed)
    c = 50 * np.exp(np.cumsum(r.normal(0, 0.02, n)))
    c = np.round(c, 1)
    o = np.round(c * (1 + r.normal(0, 0.005, n)), 1)
    h = np.maximum(o, c) + 0.1
    l = np.minimum(o, c) - 0.1
    return bars("2330", c, opens=o, highs=h, lows=l)


def feats(df, i, factors=None):
    df = df.copy()
    if factors is not None:
        df = df.merge(factors, on=["code", "date"], how="left")
        df["factor"] = df["factor"].fillna(1.0)
    p = prepare_panel(df, None)
    ev = pd.DataFrame({"code": [p.at[i, "code"]], "date": [p.at[i, "date"]], "row": [i]})
    return stock_features(pit_adjusted(p), ev).iloc[0]


def test_no_lookahead():
    df = walk()
    i = 550
    a = feats(df, i)
    fut = df.copy()
    for k in ("open", "high", "low", "close"):
        x = fut.loc[i + 1:, k].to_numpy() * 3
        t = tick_of(x)
        fut.loc[i + 1:, k] = np.round(x / t) * t  # 維持合法升降單位，避免觸發資料品質旗標
    f = pd.DataFrame({"code": ["2330"], "date": [df.at[i + 3, "date"]], "factor": [0.9]})
    b = feats(fut, i, factors=f)
    for k in FEATS_T:
        assert (pd.isna(a[k]) and pd.isna(b[k])) or np.isclose(a[k], b[k]), k
    assert not np.isclose(a["gap_t1"], b["gap_t1"])


def test_zero_price_rows_ignored_in_pos252():
    df = walk()
    i, z = 550, 450
    a = df.copy()
    a.loc[z, ["open", "high", "low", "close"]] = 0.0
    b = df.copy()
    b.loc[z, ["open", "high", "low", "close"]] = df.at[z - 1, "close"]
    fa, fb = feats(a, i), feats(b, i)
    assert np.isclose(fa["pos252_t"], fb["pos252_t"])
    assert 0 <= fa["pos252_t"] <= 100


def flat(n=300, px=10.0):
    return np.full(n, px)


def test_spring_reclaim_rule():
    n = 300
    c = flat(n)
    o, h, l = c.copy(), c + 0.1, c - 0.1
    t1 = n - 2  # T−1；事件 T = n−1
    l[t1], o[t1], c[t1], h[t1] = 9.5, 9.8, 10.05, 10.1
    df = bars("1101", c, opens=o, highs=h, lows=l)
    assert bool(feats(df, n - 1)["spring_reclaim"]) is True
    c2 = c.copy(); c2[t1] = 9.7  # 收不回區間低點
    df2 = bars("1101", c2, opens=o, highs=np.maximum(h, c2), lows=l)
    assert bool(feats(df2, n - 1)["spring_reclaim"]) is False


def test_prior_20d_breakout_rule():
    n = 300
    c = flat(n)
    c[n - 2] = 10.5
    df = bars("1101", c, highs=np.maximum(flat(n) + 0.1, c), lows=c - 0.1)
    assert bool(feats(df, n - 1)["prior_20d_breakout"]) is True
    c[n - 2] = 10.05
    df = bars("1101", c, highs=np.maximum(flat(n) + 0.1, c), lows=c - 0.1)
    assert bool(feats(df, n - 1)["prior_20d_breakout"]) is False


def test_bullish_fvg_rule():
    n = 300
    c = flat(n)
    h, l = c + 0.1, c - 0.1
    l[n - 2], c[n - 2], h[n - 2] = 10.2, 10.3, 10.4  # T−1 低 10.2 > T−3 高 10.1×1.0025
    df = bars("1101", c, opens=c, highs=h, lows=l)
    assert bool(feats(df, n - 1)["bullish_fvg"]) is True
    l[n - 2] = 10.11
    df = bars("1101", c, opens=c, highs=h, lows=l)
    assert bool(feats(df, n - 1)["bullish_fvg"]) is False


def test_market_regime():
    d = pd.bdate_range("2019-01-01", periods=200).strftime("%Y-%m-%d")
    up = pd.DataFrame({"date": d, "close": np.linspace(10000, 12000, 200)})
    dn = pd.DataFrame({"date": d, "close": np.linspace(12000, 10000, 200)})
    assert market_features(up).iloc[-1]["mkt_regime_t"] == "bull"
    assert market_features(dn).iloc[-1]["mkt_regime_tm1"] == "bear"


def test_pattern_survives_one_flag_row():
    n = 400
    c = np.full(n, 10.0)
    c[n - 2] = 10.5
    v = np.full(n, 2_000_000)
    v[n - 150] = 0  # 一列無成交（F_NO_TRADE）
    df = bars("1101", c, highs=np.maximum(np.full(n, 10.1), c), lows=c - 0.1, vols=v)
    assert bool(feats(df, n - 1)["prior_52w_breakout"]) is True
