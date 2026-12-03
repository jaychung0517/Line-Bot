import numpy as np
import pandas as pd

from research_v2.shadow.index_log import build


def test_build_marks_changes_and_fills_next_day():
    n = 400
    d = pd.bdate_range("2025-06-02", periods=n).strftime("%Y-%m-%d")
    c = np.r_[np.linspace(100, 130, 300), np.linspace(130, 100, 60), np.linspace(100, 125, 40)]
    hist = pd.DataFrame({"date": d, "close": c})
    px = {k: pd.DataFrame({"date": d, "Open": 10.0, "Close": 10.5}) for k in ("0050", "00631L")}
    log = build(hist, px, log_from=d[250])
    assert log["date"].iloc[0] == d[250] and log["change"].any()
    ch = log[log["change"]]
    first = ch.iloc[0]
    assert first["reason"] and first["trade_date"] == d[list(d).index(first["date"]) + 1]
    assert first["o_0050"] == 10.0 and first["c_00631L"] == 10.5 and np.isfinite(first["gap_open_vs_close"])
    assert not log.loc[~log["change"], "reason"].astype(bool).any()
