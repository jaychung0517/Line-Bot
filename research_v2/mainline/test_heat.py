import numpy as np
import pandas as pd

from research_v2.mainline.conftest_helpers import bars
from research_v2.mainline.events import prepare_panel
from research_v2.mainline.features import pit_adjusted
from research_v2.mainline.heat import attach_heat, industry_heat

N = 80


def make(n_x=6, n_y=6, bump_day=None, bump_code="1001"):
    frames, ind = [], []
    for j in range(n_x + n_y):
        code = str(1001 + j)
        v = np.full(N, 1_000_000)
        df = bars(code, np.full(N, 10.0) + 0.05 * j, vols=v)
        if bump_day is not None and code == bump_code:
            df.loc[bump_day, "money"] = df.at[bump_day, "money"] * 50
        frames.append(df)
        ind.append((code, "X" if j < n_x else "Y", "twse"))
    p = prepare_panel(pd.concat(frames, ignore_index=True).sort_values(["code", "date"]), None)
    return pit_adjusted(p), pd.DataFrame(ind, columns=["code", "industry", "market"])


def ev_at(adj, code, day):
    d = sorted(adj["date"].unique())[day]
    return pd.DataFrame({"code": [code], "date": [d]})


def test_heat_a_uses_tm1_only():
    T = 70
    a, ind = make()
    b, _ = make(bump_day=T)
    none = pd.DataFrame(columns=["code", "date"])
    ha = attach_heat(ev_at(a, "1002", T), industry_heat(a, ind, none), ind)
    hb = attach_heat(ev_at(b, "1002", T), industry_heat(b, ind, none), ind)
    assert np.isclose(ha.at[0, "heat_a"], hb.at[0, "heat_a"])
    c, _ = make(bump_day=T - 1)
    hc = attach_heat(ev_at(c, "1002", T), industry_heat(c, ind, none), ind)
    assert hc.at[0, "heat_a"] > ha.at[0, "heat_a"] * 1.5  # X 占比約 0.5 → 0.9


def test_unknown_when_lt5_members():
    a, ind = make(n_x=4)
    none = pd.DataFrame(columns=["code", "date"])
    h = attach_heat(ev_at(a, "1001", 70), industry_heat(a, ind, none), ind)
    assert h.at[0, "heat_a_b"] == "UNKNOWN" and np.isnan(h.at[0, "heat_a"])


def test_heat_c_counts_window_tm5_tm1():
    a, ind = make()
    dates = sorted(a["date"].unique())
    T = 70
    evs = pd.DataFrame({"code": ["1003", "1004", "1005"], "date": [dates[T - 6], dates[T - 1], dates[T]]})
    h = attach_heat(ev_at(a, "1002", T), industry_heat(a, ind, evs), ind)
    assert h.at[0, "heat_c_n"] == 1
    assert h.at[0, "heat_c_nb"] == "1"
