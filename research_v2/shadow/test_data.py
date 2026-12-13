import datetime
import sys
import types

import pandas as pd

from research_v2.shadow.data import ProductionProvider


def fake_ps(rt_date="20261202"):
    m = types.ModuleType("pattern_scanner_stage1_integrated")
    m.now_tw = lambda: datetime.datetime(2026, 12, 2, 15, 40)
    m.fetch_universe = lambda: {"1101": ("台泥", ".TW")}
    idx = pd.DatetimeIndex(["2026-11-28", "2026-12-01"])
    hist = pd.DataFrame({"Open": [1.0, 1], "High": [1.0, 1], "Low": [1.0, 1], "Close": [1.0, 1], "Volume": [1.0, 1]}, index=idx)
    m.load_history = lambda tickers, now: {"1101.TW": hist}
    m.fetch_realtime = lambda items: {"1101": {"date": rt_date, "open": 2.0, "high": 2.0, "low": 2.0, "close": 2.0,
                                               "volume": 1000.0}}

    def merge_today(df, rt):
        day = pd.Timestamp(rt["date"])
        return pd.concat([df[df.index < day], pd.DataFrame([{"Open": 2.0, "High": 2.0, "Low": 2.0, "Close": 2.0,
                                                               "Volume": 1000.0}], index=[day])])
    m.merge_today = merge_today
    m.download_history = lambda *a, **k: {}
    return m


def test_mis_date_format_yyyymmdd(monkeypatch):
    monkeypatch.setitem(sys.modules, "pattern_scanner_stage1_integrated", fake_ps())
    monkeypatch.setattr("research_v2.shadow.data._taiex", lambda ps, today: None)
    d = ProductionProvider().load()
    assert d["coverage"] == 1.0 and d["market_open"] and d["today"] == "2026-12-02"
    assert pd.Timestamp("2026-12-02") in d["frames"]["1101.TW"].index
