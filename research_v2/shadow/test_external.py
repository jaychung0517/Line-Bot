import json

import numpy as np
import pandas as pd

from research_v2.shadow.external import (merge_signals, parse_code, parse_date, snapshot_signals, summary_table, track_external,
                                         watchlist_signals)
from research_v2.shadow.rules import frames_to_panel
from research_v2.shadow.run import run
from research_v2.shadow.test_run import Fake, read
from research_v2.shadow.testkit import dates, frame, trend


def test_parse_date_formats():
    t = "2026-12-03"
    assert parse_date("2026/12/2", t) == "2026-12-02"
    assert parse_date("12/2", t) == "2026-12-02"
    assert parse_date("2026-12-02", t) == "2026-12-02"
    assert parse_date("12/31", "2027-01-03") == "2026-12-31"
    assert parse_date("12/9", t) is None and parse_date("abc", t) is None
    assert parse_date("12/2/2026", t) == "2026-12-02" and parse_date("2026/12/2 0:00:00", t) == "2026-12-02"


def test_parse_code():
    assert [parse_code(x) for x in ["2330", "2330 台積電", "00631L", "50", "50.0", "6488.TWO", "台積電"]] == \
        ["2330", "2330", "00631L", "0050", "0050", "6488", ""]


def test_snapshot_and_watchlist_signals(tmp_path):
    snap = {"date": "2026-12-01", "status": "confirmed", "records": [
        {"stock_code": "2330", "stock_name": "台積電", "section": "momentum"},
        {"stock_code": "2317", "stock_name": "鴻海", "section": "spring"}]}
    (tmp_path / "2026-12-01.json").write_text(json.dumps(snap), encoding="utf-8")
    (tmp_path / "2026-12-02.json").write_text(json.dumps({**snap, "date": "2026-12-02", "status": "provisional"}),
                                              encoding="utf-8")
    s = snapshot_signals(tmp_path)
    assert len(s) == 2 and set(s["source"]) == {"主程式｜動能突破", "主程式｜彈簧"}
    w = tmp_path / "w.csv"
    pd.DataFrame({"日期": ["12/2", "", "12/1"], "代碼": ["2454", "1101", "2330 台積電"], "型態／理由": ["杯柄", "", ""],
                  "備註": ["", "", "回測頸線"]}).to_csv(w, index=False)
    ws = watchlist_signals(w, "2026-12-03", {"2454": "聯發科"})
    assert list(ws["code"]) == ["2454", "2330"] and ws.iloc[0]["name"] == "聯發科" and ws.iloc[1]["note"] == "回測頸線"
    m = merge_signals(s, [s, ws])
    assert len(m) == 4


def test_track_external_horizons_and_rule40():
    n = 80
    d = dates(n)
    panel = frames_to_panel({"1101.TW": frame(trend(n, 50, 0.004), d)})
    ds = d.strftime("%Y-%m-%d")
    sig = pd.DataFrame([{"source": "我的觀察", "code": "1101", "date": ds[10], "name": "", "note": ""},
                        {"source": "我的觀察", "code": "1101", "date": ds[-1], "name": "", "note": ""},
                        {"source": "我的觀察", "code": "9999", "date": ds[10], "name": "", "note": ""}])
    p = track_external(sig, panel, None)
    a, b, c = p.iloc[0], p.iloc[1], p.iloc[2]
    assert a["entry_date"] == ds[11] and a["ret5"] > 0 and a["ret20"] > a["ret5"]
    assert a["r40_status"] == "CLOSED" and a["r40_reason"] in ("TARGET", "MAX_HOLD", "TIME")
    assert b["status"] == "PENDING" and c["status"] == "NO_DATA"
    assert any("我的觀察" in line for line in summary_table(p))


def test_run_with_snapshots_and_watchlist(tmp_path):
    f = Fake()
    last = f.d[-30].strftime("%Y-%m-%d")
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    (snaps / f"{last}.json").write_text(json.dumps({"date": last, "status": "confirmed", "records": [
        {"stock_code": "2002", "stock_name": "測試二", "section": "breakout"}]}), encoding="utf-8")
    w = tmp_path / "w.csv"
    pd.DataFrame({"日期": [last], "代碼": ["1101"], "型態／理由": ["測試"], "備註": [""]}).to_csv(w, index=False)
    out = tmp_path / "out"
    run(f, out, backfill_from=f.d[-3].strftime("%Y-%m-%d"), snapshots_dir=snaps, watchlist_csv=w)
    e = read(out, "ext_positions.csv")
    assert set(e["source"]) == {"主程式｜突破", "我的觀察"} and (e["status"] == "OPEN").all()
    assert "主選股程式與我的觀察清單" in (out / "summary.md").read_text(encoding="utf-8")
