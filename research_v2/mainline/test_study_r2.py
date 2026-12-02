import numpy as np
import pandas as pd

from research_v2.mainline.exits import SWING_IDS
from research_v2.mainline.study_r2 import block_null, fold_train_mask, run

FACT = {"ratio_bucket": "ratio_bucket", "pos252_t_b": "pos252_t_b", "mkt_regime_tm1": "mkt_regime_tm1"}


def synth(n=6000, seed=0, plant=True):
    r = np.random.default_rng(seed)
    d = pd.Series(sorted(r.choice(pd.bdate_range("2017-01-02", "2026-11-13").strftime("%Y-%m-%d"), n)))
    ev = pd.DataFrame({"ev_id": np.arange(n), "code": [str(1000 + k % 400) for k in range(n)], "date": d,
                       "year": d.str[:4], "ratio_bucket": r.choice(["2-3", "3-5", "5+"], n),
                       "pos252_t_b": r.choice(["0-20", "50-80", "80-100"], n),
                       "mkt_regime_tm1": r.choice(["bull", "bear"], n), "low_base": r.random(n) < 0.3})
    good = ((ev["ratio_bucket"] == "5+") & (ev["mkt_regime_tm1"] == "bull")).to_numpy()
    nets = {}
    for entry in ("OPEN", "LIMIT_TC"):
        for cost, shift in (("main", 0.0), ("cons", -0.7)):
            x = r.normal(-0.5 + shift, 5, (n, len(SWING_IDS)))
            if plant:
                x[good] += 4.0
            nets[(entry, cost)] = x
    return ev, nets


def test_fold_embargo_60():
    ev, _ = synth(plant=False)
    m = fold_train_mask(ev["date"], 2021, embargo=60)
    cal = sorted(ev["date"].unique())
    first = next(k for k, x in enumerate(cal) if x >= "2021-01-01")
    assert ev.loc[m, "date"].max() < cal[first - 60]


def test_block_null_monotone():
    r = np.random.default_rng(0)
    months = np.repeat(np.arange(100), 30)
    thr = block_null(r.normal(0, 5, len(months)), months, sizes=[100, 1000], reps=200)
    assert thr[100] > thr[1000]


def test_empty_fold_recorded(tmp_path):
    ev, nets = synth(plant=False, n=3000)
    folds, oos, ctl = run(ev, nets, tmp_path, factors=FACT, patterns=["low_base"], years=[2021, 2022], reps=50)
    assert sorted(folds["year"].tolist()) == [2021, 2022] and "n_selected" in folds


def test_planted_rule_selected_often(tmp_path):
    ev, nets = synth()
    folds, oos, ctl = run(ev, nets, tmp_path, factors=FACT, patterns=["low_base"], reps=50)
    sel = oos.drop_duplicates(["year", "rule"])
    hit = sel[sel["rule"].str.contains("ratio_bucket=5\\+") & sel["rule"].str.contains("mkt_regime_tm1=bull")]
    assert hit["year"].nunique() >= 5
