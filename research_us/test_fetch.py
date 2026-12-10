import json

import numpy as np

from research_us.fetch import load_raw


def test_load_raw_parses_finmind_and_fred(tmp_path):
    rows = [{"date": "2020-01-02", "stock_id": "SPY", "Adj_Close": 9, "Close": 10, "High": 11, "Low": 9,
             "Open": 10, "Volume": 1}]
    (tmp_path / "USStockPrice_SPY.json").write_text(json.dumps({"status": 200, "data": rows}))
    (tmp_path / "FRED_DTB3.csv").write_text("observation_date,DTB3\n2020-01-02,1.5\n2020-01-03,.\n")
    raw = load_raw(tmp_path)
    assert list(raw["SPY"].columns) == ["date", "close", "adj"]
    assert raw["SPY"]["adj"].iloc[0] == 9.0
    assert raw["DTB3"]["rate"].iloc[0] == 1.5 and np.isnan(raw["DTB3"]["rate"].iloc[1])
    assert "QQQ" not in raw
