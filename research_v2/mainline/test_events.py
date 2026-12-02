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
