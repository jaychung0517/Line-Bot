import numpy as np
import pandas as pd

from research_v2.mainline.build import run
from research_v2.mainline.conftest_helpers import bars
from research_v2.mainline.events import prepare_panel
from research_v2.mainline.exits import EXIT_IDS
from research_v2.qa_rules import tick_of


def stock(code, seed, n=420):
    r = np.random.default_rng(seed)
    c = 50 * np.exp(np.cumsum(r.normal(0.0005, 0.015, n)))
    o = c * (1 + r.normal(0, 0.004, n))
    snap = lambda x: np.round(x / tick_of(x)) * tick_of(x)
    c, o = snap(c), snap(o)
    h, l = snap(np.maximum(o, c) * 1.005), snap(np.minimum(o, c) * 0.995)
    v = np.full(n, 1_500_000)
    for s in (300, 340):
        v[s] = 5_000_000
        o[s] = snap(c[s] * 0.97)
        l[s] = min(l[s], o[s])
    return bars(code, c, opens=o, highs=h, lows=l, vols=v)


def test_build_end_to_end_synthetic(tmp_path):
    df = pd.concat([stock(str(1101 + k), k) for k in range(3)], ignore_index=True)
    cal = sorted(df["date"].unique())
    panel = prepare_panel(df.sort_values(["code", "date"]), cal)
    taiex = pd.DataFrame({"date": cal, "close": np.linspace(10000, 11000, len(cal))})
    ind = pd.DataFrame({"code": ["1101", "1102", "1103"], "industry": "X", "market": "twse"})
    ev, tr = run(panel, cal, taiex, ind, tmp_path, jobs=1)
    assert (tmp_path / "events_features.parquet").exists() and (tmp_path / "trades.parquet").exists()
    entered = int((ev["entry_status"] == "OK").sum())
    assert entered >= 3
    assert len(tr) == entered * len(EXIT_IDS) * 2
    assert set(tr["cost"]) == {"main", "cons"}
    assert {"gap_t1_b", "heat_a_b", "heat_b_b", "heat_c_b", "mkt_regime_tm1", "pos252_t_b"} <= set(ev.columns)
