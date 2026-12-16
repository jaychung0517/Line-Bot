import json

import numpy as np
import pandas as pd
import pytest

from research_ema.index import INDEX_VERSIONS, etf50_ohlc, tx_continuous


def write(raw, name, rows):
    (raw / name).write_text(json.dumps({"status": 200, "data": rows}))


def fx(date, contract, o, h, l, c, session="position", vol=10):
    return {"date": date, "futures_id": "TX", "contract_date": contract, "open": o, "max": h, "min": l, "close": c,
            "volume": vol, "settlement_price": c, "trading_session": session}


def test_tx_continuous_chain_on_roll(tmp_path):
    write(tmp_path, "TaiwanFuturesDaily_TX.json", [
        fx("2020-01-02", "202001", 99, 101, 98, 100), fx("2020-01-02", "202002", 101, 103, 100, 102),
        fx("2020-01-02", "202001/202002", 1, 1, 1, 1), fx("2020-01-02", "202001", 5, 5, 5, 5, session="after_market"),
        fx("2020-01-03", "202002", 103, 105, 101, 104)])
    t = tx_continuous(tmp_path)
    assert t["date"].tolist() == ["2020-01-02", "2020-01-03"] and t["contract"].tolist() == ["202001", "202002"]
    assert t["c"].tolist() == pytest.approx([100, 100 * 104 / 102])
    assert t["o"].iloc[1] == pytest.approx(103 * 100 / 102) and t["o"].iloc[0] == 99
    assert t["roll"].tolist() == [False, True]


def test_etf50_sim_splices_to_actual(tmp_path):
    write(tmp_path, "TaiwanStockPrice_0050.json", [
        {"date": "2003-06-30", "open": 49, "max": 51, "min": 48, "close": 50},
        {"date": "2003-07-01", "open": 50, "max": 56, "min": 50, "close": 55}])
    write(tmp_path, "TaiwanStockDividendResult_0050.json", [])
    taiex = pd.DataFrame({"date": ["2003-06-26", "2003-06-27", "2003-06-30", "2003-07-01"],
                          "taiex_open": [99, 105, 111, 121], "taiex_high": [101, 111, 122, 125],
                          "taiex_low": [98, 104, 110, 119], "taiex_close": [100, 110, 121, 121]})
    e = etf50_ohlc(tmp_path, taiex)
    drift = (0.034 - 0.0043) / 252
    p1 = 50 / (1 + 0.1 + drift)
    assert e["c"].tolist() == pytest.approx([p1 / (1 + 0.1 + drift), p1, 50, 55])
    assert e["src"].tolist() == ["sim", "sim", "actual", "actual"]
    assert e["o"].iloc[1] == pytest.approx(105 * p1 / 110) and e["o"].iloc[2] == 49


def test_index_versions_count():
    names = [v[0] for v in INDEX_VERSIONS]
    assert len(names) == 16 and "tx_both_base_main" in names and "e50_long_step_cons" in names
