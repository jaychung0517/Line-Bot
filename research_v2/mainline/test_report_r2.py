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
    assert "同期大盤" in txt and "超額" in txt and "獨立波段數" in txt
    assert "### 大盤調整基準" in txt
