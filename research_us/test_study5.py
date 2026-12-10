import numpy as np
import pandas as pd

from research_us.study5 import OUT_LEVELS, apply_picks, versions


def _c(d, r):
    return pd.DataFrame({"date": d, "equity": np.cumprod(1 + np.asarray(r, float))})


def test_apply_picks_uses_each_years_pick():
    d = ["2000-01-03", "2000-06-01", "2001-01-02", "2001-06-01", "2002-01-02"]
    a = _c(d, [0, 0.10, 0.10, 0.10, 0.10])
    b = _c(d, [0, 0.20, -0.5, 0.20, 0.20])
    picks = pd.DataFrame({"年": ["2001", "2002"], "選中": ["A", "B"]})
    ch = apply_picks({"A": a, "B": b}, picks)
    assert ch["date"].tolist() == d[2:]
    assert np.allclose(ch["equity"].to_numpy(), [1.1, 1.21, 1.21 * 1.2])


def test_versions_cover_out_levels():
    v = versions()
    assert OUT_LEVELS == [0.0, 0.25, 0.5, 0.75, 1.0]
    assert set(v) == set(OUT_LEVELS)
    assert all(len(ps) == 1008 for ps in v.values())
    assert all(p.b_out_expo == lv and p.use_b and not p.use_i for lv, ps in v.items() for p in ps.values())


def test_apply_picks_first_year_without_history_starts_at_first_day():
    d = ["2000-01-03", "2000-06-01", "2001-01-02"]
    a = _c(d, [0, 0.10, 0.10])
    ch = apply_picks({"A": a}, pd.DataFrame({"年": ["2000", "2001"], "選中": ["A", "A"]}))
    assert ch["date"].tolist() == d and np.allclose(ch["equity"].to_numpy(), [1.0, 1.1, 1.21])


def test_versions_with_min_dd():
    v = versions(dds=[20.0, 25.0, 30.0, 35.0])
    assert all(len(ps) == 7 * 6 * 4 * 4 for ps in v.values())
    assert min(p.dd for ps in v.values() for p in ps.values()) == 20.0
