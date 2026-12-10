import numpy as np
import pandas as pd

from research_us.instruments import FEE_LEV, calibrate, daily_returns, rmse, sim_error


def _df(n=5, etf_close=None, etf_adj=None, l2=None, l3=None, rate=5.0):
    d = pd.bdate_range("2020-01-01", periods=n).strftime("%Y-%m-%d")
    base = np.array([100 * 1.01 ** i for i in range(n)])
    nan = np.full(n, np.nan)
    return pd.DataFrame({"date": d, "sig_close": base,
                         "etf_close": base if etf_close is None else etf_close,
                         "etf_adj": base if etf_adj is None else etf_adj,
                         "l2_adj": nan if l2 is None else l2, "l3_adj": nan if l3 is None else l3,
                         "rate": rate})


def test_withholding_on_dividend_day():
    r = daily_returns(_df(n=2, etf_close=[100, 100], etf_adj=[100, 101]))
    assert np.isclose(r["r_1x"].iloc[0], 0.007)


def test_sim_leveraged_formula():
    r = daily_returns(_df(n=2, etf_close=[100, 100], etf_adj=[100, 101], rate=5.0), spread=0.5)
    assert np.isclose(r["r_3x"].iloc[0], 3 * 0.01 - 2 * 0.055 / 252 - FEE_LEV / 252)
    assert np.isclose(r["r_2x"].iloc[0], 2 * 0.01 - 1 * 0.055 / 252 - FEE_LEV / 252)


def test_spread_dict_per_lever():
    r = daily_returns(_df(n=2, etf_adj=[100, 101], etf_close=[100, 101], rate=0.0), spread={2: 0.0, 3: 1.0})
    assert np.isclose(r["r_2x"].iloc[0], 0.02 - FEE_LEV / 252)
    assert np.isclose(r["r_3x"].iloc[0], 0.03 - 2 * 0.01 / 252 - FEE_LEV / 252)


def test_splice_actual_after_listing():
    l3 = np.array([np.nan, np.nan, 50.0, 55.0, 55.0])
    r = daily_returns(_df(n=5, l3=l3))
    # 第 2 列（日期索引 2）是上市第一天，沒有前一日價 → 模擬；第 3 列起實際
    assert r["src_3x"].tolist() == ["sim", "sim", "actual", "actual"]
    assert np.isclose(r["r_3x"].iloc[2], 0.10) and r["r_3x"].notna().all()


def test_cash_floor_zero():
    r = daily_returns(_df(n=2, rate=0.2))
    assert r["r_cash"].iloc[0] == 0.0
    r = daily_returns(_df(n=2, rate=4.5))
    assert np.isclose(r["r_cash"].iloc[0], 0.04 / 252)


def test_sim_error_and_calibrate_recover_spread():
    n = 600
    rng = np.random.default_rng(0)
    adj = 100 * np.cumprod(1 + rng.normal(0.0004, 0.01, n))
    d = _df(n=n, etf_close=adj, etf_adj=adj, rate=3.0)
    d["date"] = pd.bdate_range("2018-01-01", periods=n).strftime("%Y-%m-%d")
    true = daily_returns(d, spread=1.0)
    d["l3_adj"] = 10 * np.r_[1.0, np.cumprod(1 + true["r_3x"].to_numpy())]
    d["l2_adj"] = 10 * np.r_[1.0, np.cumprod(1 + true["r_2x"].to_numpy())]
    assert calibrate(d) == {2: 1.0, 3: 1.0}
    err = sim_error(d, {2: 1.0, 3: 1.0})
    assert set(err.columns) == {"標的", "年", "實際%", "模擬%", "差%"}
    assert max(rmse(err).values()) < 1e-6


def test_no_withholding_on_rounding_noise():
    # 沒有配息，只是收盤與還原價各自四捨五入到小數 2 位 → 不該扣任何預扣稅
    rng = np.random.default_rng(1)
    px = 100 * np.cumprod(1 + rng.normal(0, 0.01, 300))
    close = np.round(px, 2)
    adj = np.round(px * 0.5, 2)
    r = daily_returns(_df(n=300, etf_close=close, etf_adj=adj))
    r_tr = pd.Series(adj).pct_change().iloc[1:].to_numpy()
    assert np.allclose(r["r_1x"].to_numpy(), r_tr)
