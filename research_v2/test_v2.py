import numpy as np
import pandas as pd

from research_v2.corporate_actions import adjusted_prices, roc_date
from research_v2.qa_rules import FLAGS, events, flag_rows, off_tick


def bars(code, closes, start="2020-01-01", vol=2_000_000):
    d = pd.bdate_range(start, periods=len(closes)).strftime("%Y-%m-%d")
    c = np.array(closes, float)
    return pd.DataFrame({"code": code, "date": d, "open": c, "high": c, "low": c, "close": c,
                         "volume": vol, "money": (c * vol).astype("int64"), "turnover": 100, "spread": 0.0})


def test_roc_date_formats():
    assert roc_date("105年01月06日") == "2016-01-06"
    assert roc_date("105/01/07") == "2016-01-07"
    assert roc_date("1050108") == "2016-01-08"


def test_off_tick_grid():
    p = np.array([9.99, 10.05, 10.02, 55.1, 55.15, 120.5, 120.3, 0.0])
    assert off_tick(p).tolist() == [False, False, True, False, True, False, True, False]


def test_adjusted_prices_backward_only_before_event():
    px = bars("1101", [100, 100, 95, 95])  # 第 3 天除息 5 元
    f = pd.DataFrame({"code": ["1101"], "date": [px["date"][2]], "factor": [0.95]})
    out = adjusted_prices(px, f)
    assert np.allclose(out["adj_close"], [95, 95, 95, 95])
    assert np.allclose(out["adj"], [0.95, 0.95, 1, 1])


def test_limit_breach_explained_by_official_action():
    px = bars("2387", [14.85] * 3 + [15.60] + [20.0])  # 減資後參考價 15.62，最後一天 +28% 為真異常
    act = pd.DataFrame({"code": ["2387"], "date": [px["date"][3]], "factor": [15.62 / 14.85]})
    a = flag_rows(px.copy(), None, None)
    b = flag_rows(px.copy(), None, act)
    assert a["F_LIMIT"].sum() == 1 and b["F_LIMIT"].sum() == 1  # 3.6% 本來就不超限
    big = bars("1456", [4.41] * 3 + [10.02])  # 彌補虧損減資，參考價 10.02
    act2 = pd.DataFrame({"code": ["1456"], "date": [big["date"][3]], "factor": [10.02 / 4.41]})
    assert flag_rows(big.copy(), None, None)["F_LIMIT"].sum() == 1
    r = flag_rows(big.copy(), None, act2)
    assert r["F_LIMIT"].sum() == 0 and r["limit_explained"].sum() == 1


def test_event_window_excludes_flagged_rows():
    c = [10.0] * 120
    px = bars("1234", c, vol=1_000_000)
    px.loc[100, ["volume"]] = 3_000_000
    px.loc[100, ["close", "high"]] = 10.5  # 紅 K 爆量
    df = flag_rows(px, None)
    ev = events(df)
    assert len(ev) == 1 and bool(ev["clean"].iloc[0])
    px.loc[110, "volume"] = 0  # 觀察窗內停牌
    ev2 = events(flag_rows(px, None))
    assert not bool(ev2["clean"].iloc[0]) and bool(ev2["win_F_NO_TRADE"].iloc[0])
    assert set(FLAGS) >= {"F_NO_TRADE", "F_LIMIT"}
