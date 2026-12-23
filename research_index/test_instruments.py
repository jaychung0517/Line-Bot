import numpy as np
import pandas as pd

from research_index.instruments import CASH, DIV_PRE2003, FEE_50, L2_DRAG, daily_returns


def series(n=10):
    d = pd.bdate_range("2002-12-26", periods=n).strftime("%Y-%m-%d")
    px = 100 * np.cumprod(np.full(n, 1.01))
    df = pd.DataFrame({"date": d, "taiex_close": px, "tr": np.nan, "etf50_adj": np.nan, "l2_adj": np.nan,
                       "tx_cont": px})
    df.loc[df["date"] >= "2003-01-02", "tr"] = 100 * np.cumprod(np.full(int((df["date"] >= "2003-01-02").sum()), 1.012))
    df.loc[df.index >= 6, "etf50_adj"] = 50 * np.cumprod(np.full(n - 6, 1.02))
    return df


def test_splice_before_and_after_listing():
    r = daily_returns(series()).set_index("date")
    d = r.index.tolist()
    pre = d[1]                      # 2003 前：價格報酬 + 股息假設
    assert np.isclose(r.at[pre, "r_tr"], 0.01 + DIV_PRE2003 / 252)
    post = d[-1]
    assert np.isclose(r.at[post, "r_tr"], 0.012)
    assert np.isclose(r.at[d[4], "r_50"], r.at[d[4], "r_tr"] - FEE_50 / 252)     # 上市前模擬（結果去掉了第一列，d[k] = 原始第 k+1 列）
    assert np.isclose(r.at[post, "r_50"], 0.02)                                     # 上市後實際
    assert np.isclose(r.at[d[5], "r_50"], r.at[d[5], "r_tr"] - FEE_50 / 252)     # 上市第一天沒有前一日價，用模擬
    assert np.isclose(r.at[d[6], "r_50"], 0.02)                                     # 上市第二天起用實際
    assert np.isclose(r.at[post, "r_l2"], 2 * 0.012 - L2_DRAG / 252)                # 正 2 上市前 = 2 × 報酬指數
    assert np.isclose(r.at[post, "r_cash"], CASH / 252) and np.isclose(r.at[post, "r_tx"], 0.01)


def test_split_day_uses_adjusted_series():
    df = series(20)
    df["l2_adj"] = np.r_[np.full(10, np.nan), 10 * np.cumprod(np.full(10, 1.01))]
    r = daily_returns(df)
    assert r["r_l2"].min() > -0.5


def test_actual_halt_keeps_real_jump():
    """停牌日報酬 0，復牌日用停牌前最後價，不得回傳 NaN（否則會被模擬報酬取代）。"""
    from research_index.instruments import _actual
    r = _actual(pd.Series([np.nan, 100, 110, np.nan, np.nan, 99.0]))
    assert np.isnan(r[0]) and np.isnan(r[1])
    np.testing.assert_allclose(r[2:], [0.1, 0, 0, -0.1])
