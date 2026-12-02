import numpy as np

from research_v2.mainline.conftest_helpers import bars
from research_v2.mainline.events import build_events, prepare_panel


def spike_panel(n=400, spikes=(300,), base=1_000_000, mult=3):
    v = np.full(n, base)
    o = np.full(n, 10.0)
    c = np.full(n, 10.0)
    for s in spikes:
        v[s] = base * mult
        c[s] = 10.5  # 紅 K
    df = bars("1101", c, opens=o, vols=v)
    return prepare_panel(df, calendar=list(df["date"]))


def test_ratio_denominators_exclude_T():
    ev = build_events(spike_panel(), calendar=None)
    e = ev.iloc[0]
    assert e["r_prev1"] == 3.0 and e["r_avg5"] == 3.0 and e["r_avg60"] == 3.0
    assert e["ratio_max"] == 3.0 and e["ratio_bucket"] == "3-5"


def test_first_in_20d():
    ev = build_events(spike_panel(spikes=(300, 310)), calendar=None)
    assert ev["first_in_20d"].tolist() == [True, False]
    ev = build_events(spike_panel(spikes=(300, 321)), calendar=None)
    assert ev["first_in_20d"].tolist() == [True, True]


def test_censored_when_no_T_plus_40():
    ev = build_events(spike_panel(n=330, spikes=(300,)), calendar=None)
    assert bool(ev.iloc[0]["censored"]) is True
    ev = build_events(spike_panel(n=400, spikes=(300,)), calendar=None)
    assert bool(ev.iloc[0]["censored"]) is False


def test_warm252_false_before_252_bars():
    ev = build_events(spike_panel(spikes=(200, 300)), calendar=None)
    assert ev["warm252"].tolist() == [False, True]


def test_first_in_20d_ignores_illiquid_events():
    n = 400
    v = np.full(n, 300_000)
    v[300] = 900_000          # 爆量紅 K，但前 5 日均量 30 萬：非流動性事件
    v[301:] = 1_200_000
    v[310] = 4_000_000        # 流動性事件
    o, c = np.full(n, 10.0), np.full(n, 10.0)
    c[300] = c[310] = 10.5
    df = bars("1101", c, opens=o, vols=v)
    ev = build_events(prepare_panel(df, calendar=list(df["date"])), calendar=None)
    e = ev.set_index("row")
    assert not e.at[300, "liquid"] and e.at[310, "liquid"]
    assert bool(e.at[310, "first_in_20d"]) is True


def test_warm252_counts_valid_rows():
    n = 400
    v = np.full(n, 1_000_000)
    v[:100] = 0            # 前 100 列無成交（旗標列）
    v[300] = 3_000_000
    o, c = np.full(n, 10.0), np.full(n, 10.0)
    c[300] = 10.5
    df = bars("1101", c, opens=o, vols=v)
    ev = build_events(prepare_panel(df, calendar=list(df["date"])), calendar=None)
    assert bool(ev.set_index("row").at[300, "warm252"]) is False
