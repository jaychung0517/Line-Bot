import numpy as np
import pandas as pd

from research_v2.mainline.build_r2 import run
from research_v2.mainline.events import prepare_panel
from research_v2.mainline.exits import SWING_IDS
from research_v2.mainline.features import bucketize_r2
from research_v2.mainline.test_build import stock


def test_build_r2_synthetic(tmp_path):
    df = pd.concat([stock(str(1101 + k), k) for k in range(3)], ignore_index=True)
    cal = sorted(df["date"].unique())
    panel = prepare_panel(df.sort_values(["code", "date"]), cal)
    taiex = pd.DataFrame({"date": cal, "close": np.linspace(10000, 11000, len(cal))})
    ind = pd.DataFrame({"code": ["1101", "1102", "1103"], "industry": "X", "market": "twse"})
    ev, tr = run(panel, cal, taiex, ind, tmp_path, jobs=1)
    assert (tmp_path / "events_r2.parquet").exists() and (tmp_path / "trades_r2.parquet").exists()
    filled = int((ev["entry_OPEN"] == "OK").sum() + (ev["entry_LIMIT_TC"] == "OK").sum())
    assert filled >= 3 and len(tr) == filled * len(SWING_IDS) * 2
    assert set(tr["entry"]) <= {"OPEN", "LIMIT_TC"} and "censored60" in ev
    assert {"mkt_ret20_tm1_b", "avg_body10_b", "atr_pct14_b", "vma_20_60_b", "ret_5_b"} <= set(ev.columns)


def test_bucketize_r2_na():
    df = pd.DataFrame({"mkt_ret20_tm1": [np.nan, 6.0], "avg_body10": [1.0, np.nan], "atr_pct14": [4.0, 8.0],
                       "vma_20_60": [0.5, 3.0], "ret_5": [-1.0, 12.0]})
    b = bucketize_r2(df)
    assert b["mkt_ret20_tm1_b"].tolist() == ["NA", ">5"] and b["avg_body10_b"].tolist() == ["<=1.5", "NA"]
    assert b["atr_pct14_b"].tolist() == ["3~5", ">7"] and b["ret_5_b"].tolist() == ["<=0", ">10"]
