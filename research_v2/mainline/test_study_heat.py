import pandas as pd

from research_v2.mainline.study_heat import label


def test_label_thresholds():
    a = pd.Series([1.5, 1.49, 0.79, 0.79, 2.0, None])
    b = pd.Series([0.1, 5.0, -0.1, 0.1, -1.0, 1.0])
    assert list(label(a, b)) == ["熱門", "普通", "冷門", "普通", "普通", "未知"]
