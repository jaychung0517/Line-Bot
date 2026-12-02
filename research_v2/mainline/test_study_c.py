import numpy as np
import pandas as pd

from research_v2.mainline.generic_features import GENERIC, generic_features
from research_v2.mainline.study_c import walk_forward_split
from research_v2.mainline.test_features import feats, walk  # noqa: F401
from research_v2.mainline.events import prepare_panel
from research_v2.mainline.features import pit_adjusted
from research_v2.qa_rules import tick_of


def gen(df, i):
    p = prepare_panel(df.copy(), None)
    ev = pd.DataFrame({"code": [p.at[i, "code"]], "date": [p.at[i, "date"]], "row": [i]})
    return generic_features(pit_adjusted(p), ev).iloc[0]


def test_generic_features_no_lookahead():
    df = walk()
    i = 550
    a = gen(df, i)
    fut = df.copy()
    for k in ("open", "high", "low", "close"):
        x = fut.loc[i + 1:, k].to_numpy() * 3
        t = tick_of(x)
        fut.loc[i + 1:, k] = np.round(x / t) * t
    fut.loc[i + 1:, "volume"] = 9_000_000
    b = gen(fut, i)
    for k in GENERIC:
        assert (pd.isna(a[k]) and pd.isna(b[k])) or np.isclose(a[k], b[k]), k


def test_walk_forward_embargo():
    dates = pd.bdate_range("2016-01-04", "2020-12-31").strftime("%Y-%m-%d")
    d = pd.Series(np.repeat(dates, 2))
    tr, te = walk_forward_split(d, 2019, embargo=40)
    first = sorted(x for x in dates if x >= "2019-01-01")[0]
    cut = list(dates)[list(dates).index(first) - 40]
    assert d[tr].max() < cut and d[te].str[:4].eq("2019").all() and te.sum() == 2 * sum(x[:4] == "2019" for x in dates)


def test_run_and_report_on_synthetic(tmp_path):
    from research_v2.mainline.study_c import report, run
    r = np.random.default_rng(0)
    n = 6000
    dates = pd.Series(sorted(r.choice(pd.bdate_range("2016-01-04", "2020-12-31").strftime("%Y-%m-%d"), n)))
    ev = pd.DataFrame({"ev_id": np.arange(n), "date": dates, "year": dates.str[:4], "code": "1101",
                       "first_in_20d": True, "gap_t1": r.normal(0, 2, n), "ret_5": r.normal(0, 5, n)})
    net = pd.DataFrame({"H5": ev["ret_5"] * 0.3 + r.normal(0, 3, n)})
    res, imp, preds = run(ev, net, tmp_path, exits=["H5"], years=[2019, 2020], log=lambda *_: None)
    top = res[(res.model == "reg") & (res.top == 0.10)]["mean"].mean()
    base = res[res.model == "all"]["mean"].mean()
    assert top > base
    preds = preds.merge(ev[["ev_id", "first_in_20d"]], on="ev_id")
    assert "樣本外" in report(res, imp, preds)
