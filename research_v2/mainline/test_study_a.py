import json

import numpy as np
import pandas as pd

from research_v2.mainline.exits import EXIT_IDS
from research_v2.mainline.study_a import enumerate_combos, null_thresholds, run_stage


def synth(n=3000, seed=0):
    r = np.random.default_rng(seed)
    years = r.choice([str(y) for y in range(2016, 2027)], n)
    dates = [f"{y}-{m:02d}-{d:02d}" for y, m, d in zip(years, r.integers(1, 13, n), r.integers(1, 28, n))]
    ev = pd.DataFrame({"ev_id": np.arange(n), "code": [str(1000 + k % 300) for k in range(n)], "date": dates,
                       "year": years, "first_in_20d": True, "censored": False, "entry_status": "OK",
                       "ratio_bucket": r.choice(["2-3", "3-5", "5+"], n),
                       "pos252_t_b": r.choice(["0-20", "80-100"], n, p=[0.03, 0.97]),
                       "mkt_regime_tm1": r.choice(["bull", "bear"], n)})
    for p in ("low_base", "pattern_none"):
        ev[p] = r.random(n) < 0.5
    net = r.normal(0, 5, (n, len(EXIT_IDS)))
    good = (ev["ratio_bucket"] == "5+") & (ev["mkt_regime_tm1"] == "bull")
    net[good.to_numpy()] += 3.0
    return ev, net


FACT = {"ratio_bucket": "ratio_bucket", "pos252_t_b": "pos252_t_b", "mkt_regime_tm1": "mkt_regime_tm1"}


def test_combo_min_sample_filter():
    ev, net = synth()
    period = np.ones(len(ev), bool)
    res = enumerate_combos(ev, net, period, factors=FACT, patterns=["low_base"], min_n=100, min_dates=30)
    assert len(res) > 0 and (res["n"] >= 100).all()
    assert not res["combo"].str.contains("pos252_t_b=0-20").any()  # 3% × 3000 再交叉後不足 100 筆


def test_random_null_monotone():
    ev, net = synth()
    thr = null_thresholds(net, np.ones(len(ev), bool), sizes=[100, 1000], reps=200, q=95)
    a = thr[thr["size"] == 100].set_index("exit_id")["thr"]
    b = thr[thr["size"] == 1000].set_index("exit_id")["thr"]
    assert (a > b).mean() > 0.9


def test_validate_reads_frozen_selection_only(tmp_path):
    ev, net = synth()
    run_stage(ev, net, "train", tmp_path, factors=FACT, patterns=["low_base"], null_reps=100)
    sel = json.loads((tmp_path / "selected_train.json").read_text())
    assert any("ratio_bucket=5+" in s["combo"] and "mkt_regime_tm1=bull" in s["combo"] for s in sel)
    val = run_stage(ev, net, "validate", tmp_path, factors=FACT, patterns=["low_base"])
    assert set(zip(val["combo"], val["exit_id"])) <= {(s["combo"], s["exit_id"]) for s in sel}


def test_report_renders(tmp_path):
    from research_v2.mainline.study_a import report
    ev, net = synth()
    run_stage(ev, net, "train", tmp_path, factors=FACT, patterns=["low_base"], null_reps=50)
    run_stage(ev, net, "validate", tmp_path, factors=FACT, patterns=["low_base"])
    txt = report(ev, net, tmp_path, factors=FACT, patterns=["low_base"])
    assert "驗證期 2023–2024" in txt and "前 10 名完整指標" in txt


def test_screen_empty_subset():
    from research_v2.mainline.study_a import screen
    s = screen(np.empty((0, 3)), np.array([]))
    assert (s["n"] == 0).all() and np.isnan(s["drop5"]).all()


def test_selection_requires_4_counted_years(tmp_path):
    ev, net = synth()
    good = ((ev["ratio_bucket"] == "5+") & (ev["mkt_regime_tm1"] == "bull")).to_numpy()
    yrs = np.where(np.arange(len(ev)) % 2 == 0, "2016", "2017")
    ev.loc[good, "year"] = yrs[good]
    ev.loc[good, "date"] = [f"{y}-06-{1 + k % 27:02d}" for k, y in enumerate(yrs[good])]
    res = run_stage(ev, net, "train", tmp_path, factors=FACT, patterns=["low_base"], null_reps=50)
    sel = json.loads((tmp_path / "selected_train.json").read_text())
    assert not any("ratio_bucket=5+" in s["combo"] and "mkt_regime_tm1=bull" in s["combo"] for s in sel)


def test_validate_writes_control_group(tmp_path):
    ev, net = synth()
    run_stage(ev, net, "train", tmp_path, factors=FACT, patterns=["low_base"], null_reps=50)
    run_stage(ev, net, "validate", tmp_path, factors=FACT, patterns=["low_base"])
    ctl = pd.read_parquet(tmp_path / "combos_validate_control.parquet")
    sel = {(s["combo"], s["exit_id"]) for s in json.loads((tmp_path / "selected_train.json").read_text())}
    assert len(ctl) and not any((c, e) in sel for c, e in zip(ctl["combo"], ctl["exit_id"]))


def test_report_holdout_section(tmp_path):
    from research_v2.mainline.study_a import report
    ev, net = synth()
    for st in ("train", "validate", "holdout"):
        run_stage(ev, net, st, tmp_path, factors=FACT, patterns=["low_base"], null_reps=50)
    assert (tmp_path / "combos_holdout_control.parquet").exists()
    txt = report(ev, net, tmp_path, factors=FACT, patterns=["low_base"])
    assert "## 6. 保留期 2025–2026" in txt and "驗證通過組" in txt


def test_control_stratified_per_exit_and_report(tmp_path):
    from collections import Counter
    from research_v2.mainline.study_a import CONTROL_PER_EXIT, report
    ev, net = synth()
    for st in ("train", "validate", "holdout"):
        run_stage(ev, net, st, tmp_path, factors=FACT, patterns=["low_base"], null_reps=50)
    ctl = json.loads((tmp_path / "control_train.json").read_text())
    c = Counter(s["exit_id"] for s in ctl)
    assert len(c) == len(EXIT_IDS) and max(c.values()) <= CONTROL_PER_EXIT
    txt = report(ev, net, tmp_path, factors=FACT, patterns=["low_base"])
    assert "依出場分層" in txt and "尚未開啟" not in txt
