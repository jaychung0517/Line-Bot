import numpy as np
import pandas as pd

from research_us.study6 import CRASHES, window_stats


def test_window_stats_return_and_drawdown():
    c = pd.DataFrame({"date": ["2019-12-31", "2020-01-02", "2020-02-03", "2020-03-02", "2020-04-01"],
                      "equity": [1.0, 2.0, 2.4, 1.2, 1.8]})
    ret, dd = window_stats(c, "2020-01-01", "2020-12-31")
    assert np.isclose(ret, (1.8 / 1.0 - 1) * 100)            # 從窗口前一日收盤起算
    assert np.isclose(dd, (1.2 / 2.4 - 1) * 100)


def test_crash_windows():
    assert [n for n, _, _ in CRASHES] == ["2000–02 網路泡沫", "2007–09 金融海嘯", "2020 疫情", "2022 升息"]
