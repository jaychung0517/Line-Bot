"""籌碼指標：時點（只用前一交易日以前）、20 日視窗、投信資料起始日前不套用、融資。"""
import numpy as np
import pandas as pd

from research.fundamental_valuation_backtest.src import features as F
from research.fundamental_valuation_backtest.src import signals as S

CC = {"lookback_days": 20, "data_lag_days": 1, "inst_start": "2012-05-02"}


def _panel(cal):
    n = len(cal)
    shares = pd.DataFrame({"date": [cal[0]], "stock_id": ["1111"], "shares_issued": [1_000_000.0]})
    foreign = pd.DataFrame({"date": cal, "stock_id": "1111", "foreign_shares": np.arange(n) * 100.0})
    inst = pd.DataFrame({"date": cal, "stock_id": "1111", "name": "Investment_Trust",
                         "buy": 10.0, "sell": 0.0})
    inst = inst[inst["date"] >= "2012-05-02"]
    margin = pd.DataFrame({"date": cal, "stock_id": "1111", "margin_bal": -np.arange(n) * 1.0})
    return {"shares": shares, "foreign": foreign, "inst": inst, "margin": margin}


def test_chip_lag_window_and_inst_start():
    cal = pd.bdate_range("2012-03-01", "2012-08-31")
    p = _panel(cal)
    ev = [cal[30], cal[100]]
    df = F.chip_features(p, cal, ev, CC).set_index("date")
    # 外資：每天 +100 股，20 日變化 = 2000 股 ÷ 100 萬股
    assert np.isclose(df.loc[cal[30], "foreign_20d"], 2000 / 1e6)
    # 未來竄改：評估日當天的資料改掉不影響（只用前一交易日）
    p2 = _panel(cal)
    p2["foreign"].loc[p2["foreign"]["date"] == cal[30], "foreign_shares"] = 1e9
    df2 = F.chip_features(p2, cal, ev, CC).set_index("date")
    assert np.isclose(df2.loc[cal[30], "foreign_20d"], 2000 / 1e6)
    # 投信：cal[30] 的視窗早於 2012-05-02 → 不套用；cal[100] 視窗完整 → 20 日 × 10 股
    assert not df.loc[cal[30], "trust_avail"] and np.isnan(df.loc[cal[30], "trust_20d"])
    assert df.loc[cal[100], "trust_avail"] and np.isclose(df.loc[cal[100], "trust_20d"], 200 / 1e6)
    # 融資：每天減 1 張 → 20 日 -20,000 股
    assert np.isclose(df.loc[cal[100], "margin_20d"], -20_000 / 1e6)


def test_f4_f5_filters():
    f = pd.DataFrame({"eps": 1.0, "ttm_nm": 0.1, "fwd_pe": 5.0, "pe_p50": 10.0, "rev3m_yoy": 0.3, "gm_chg": 0.0,
                      "trust_avail": [False, True, True, True], "trust_20d": [np.nan, 0.01, -0.01, np.nan],
                      "margin_20d": [np.nan, -0.01, 0.0, 0.02]})
    base = {"rev3m_yoy_min": 0.1, "gm_change_min": -0.01}
    assert S.qualifies(f, base | {"optional_filter": "F4"}).tolist() == [True, True, False, False]
    assert S.qualifies(f, base | {"optional_filter": "F5"}).tolist() == [True, True, True, False]
