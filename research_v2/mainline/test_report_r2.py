from research_v2.mainline.report_r2 import report_r2
from research_v2.mainline.study_r2 import run
from research_v2.mainline.test_study_r2 import FACT, synth

SECTIONS = ["## 1. 方法與過程揭露", "## 2. 逐年樣本外總表", "## 3. 出場方式比較", "## 4. 進場方式比較",
            "## 5. 新因子單獨效果", "## 6. 入選頻率排行", "## 7. 條件卡", "## 8. 已知限制"]


def test_report_r2_sections(tmp_path):
    ev, nets = synth()
    folds, oos, ctl = run(ev, nets, tmp_path, factors=FACT, patterns=["low_base"], reps=50, log=lambda *_: None)
    txt = report_r2(folds, oos, ctl, ev, nets, factors=FACT, patterns=["low_base"], frozen_commit="abc1234")
    for s in SECTIONS:
        assert s in txt, s
    assert "條件" in txt and "背後的道理" in txt


def test_report_r2_market_adjusted(tmp_path):
    import numpy as np
    import pandas as pd
    ev, nets = synth()
    folds, oos, ctl = run(ev, nets, tmp_path, factors=FACT, patterns=["low_base"], reps=50, log=lambda *_: None)
    cal = sorted(ev["date"].unique())
    taiex = pd.DataFrame({"date": cal, "close": np.linspace(10000, 12000, len(cal))})
    txt = report_r2(folds, oos, ctl, ev, nets, factors=FACT, patterns=["low_base"], taiex=taiex)
    assert "同期" in txt and "超額" in txt and "beta" in txt and "**波段明細**" in txt
    assert "### 大盤調整基準" in txt


def test_market_check_beta_alpha():
    import numpy as np
    import pandas as pd
    from research_v2.mainline.report_r2 import market_check
    cal = pd.bdate_range("2020-01-01", periods=200).strftime("%Y-%m-%d")
    bench = pd.DataFrame({"date": cal, "close": 100 * np.exp(np.cumsum(np.random.default_rng(0).normal(0, .01, 200)))})
    d = np.array(cal[:150])
    c = bench.set_index("date")["close"]
    mr = np.array([(c.iloc[i + 20] / c.iloc[i] - 1) * 100 for i in range(150)])
    v = 1.0 + 1.5 * mr                      # 股票報酬 = 1% + 1.5 × 大盤
    r = market_check(d, v, bench, 20)
    assert np.isclose(r["beta"], 1.5) and np.isclose(r["alpha"], 1.0) and np.isclose(r["excess"], np.mean(v - mr))


def test_ew_index_and_episode_table():
    import numpy as np
    import pandas as pd
    from research_v2.mainline.report_r2 import episode_table, ew_index
    adj = pd.DataFrame({"code": ["A"] * 3 + ["B"] * 3, "date": ["d1", "d2", "d3"] * 2,
                        "a_close": [10, 11, 12.1, 20, 20, 18]})
    ix = ew_index(adj).set_index("date")["close"]
    assert np.isclose(ix["d2"] / ix["d1"], 1.05) and np.isclose(ix["d3"] / ix["d2"], 1 + (0.1 - 0.1) / 2)
    cal = pd.bdate_range("2020-01-01", periods=100).strftime("%Y-%m-%d")
    dates = np.array([cal[0], cal[1], cal[50], cal[52]])
    t = episode_table(dates, np.array([5.0, -1.0, -3.0, np.nan]), list(cal))
    assert len(t) == 2 and t.iloc[0]["n"] == 2 and t.iloc[1]["n"] == 1 and np.isclose(t.iloc[0]["mean"], 2.0)
