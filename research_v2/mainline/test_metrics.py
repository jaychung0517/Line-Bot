import numpy as np
import pandas as pd

from research_v2.mainline.metrics import passes, summarize


def trades(vals, dates=None, codes=None):
    n = len(vals)
    d = dates if dates is not None else pd.bdate_range("2017-01-02", periods=n).strftime("%Y-%m-%d")
    return pd.DataFrame({"net_pct": np.array(vals, float), "date": list(d), "year": [x[:4] for x in d],
                         "code": codes if codes is not None else [str(1000 + k % 7) for k in range(n)],
                         "days": 5})


def test_drop_top5():
    s = summarize(trades(range(1, 101)))
    assert np.isclose(s["mean_drop_top5"], np.mean(range(1, 96)))
    assert np.isclose(s["mean_drop_top10"], np.mean(range(1, 91)))


def test_trim5_both():
    s = summarize(trades(range(1, 101)))
    assert np.isclose(s["trim5_both"], np.mean(range(6, 96)))


def test_monthly_dd():
    d = ["2018-01-10", "2018-02-10", "2018-03-10", "2018-04-10"]
    s = summarize(trades([2, -3, -1, 4], dates=d))
    assert np.isclose(s["monthly_max_dd"], 4.0) and s["max_losing_months"] == 2


def test_profit_factor():
    s = summarize(trades([3, -1, -2, 6]))
    assert np.isclose(s["profit_factor"], 3.0) and np.isclose(s["win_rate"], 0.5)


def test_yearly_and_ci():
    d = ["2017-03-01"] * 20 + ["2018-03-01"] * 20 + ["2019-03-01"] * 20
    v = [1.0] * 20 + [-0.5] * 20 + [2.0] * 20
    s = summarize(trades(v, dates=d), ci=True)
    assert np.isclose(s["pos_year_ratio"], 2 / 3) and np.isclose(s["worst_year_mean"], -0.5)
    lo, hi = s["ci95_date_cluster"]
    assert lo <= s["mean"] <= hi


def test_passes_requires_drop_top5_positive():
    good = {"mean_drop_top5": 0.1, "pos_year_ratio": 0.8, "worst_year_mean": 0.0}
    assert passes(good, 0.7, -1)
    assert not passes({**good, "mean_drop_top5": -0.01}, 0.7, -1)
    assert not passes({**good, "pos_year_ratio": 0.6}, 0.7, -1)
    assert not passes({**good, "worst_year_mean": -1.5}, 0.7, -1)


def test_drop_top5_ceil():
    s = summarize(trades(range(1, 31)))
    assert np.isclose(s["mean_drop_top5"], np.mean(range(1, 29)))  # ceil(1.5)=2 筆
