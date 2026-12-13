import datetime as dt
import json

import pandas as pd

import shadow_notify as sn


def _setup(out):
    pd.DataFrame([
        {"rule": "R1C1", "code": "2330", "date": "2026-12-03", "t_close": 1085.0, "name": "台積電"},
        {"rule": "R1C1", "code": "2317", "date": "2026-11-20", "t_close": 200.0, "name": "鴻海"},
        {"rule": "R2A", "code": "8054", "date": "2026-12-01", "t_close": 64.0, "name": "安國"},
    ]).to_csv(out / "signals.csv", index=False)
    pd.DataFrame([
        {"rule": "R1C1", "code": "2330", "date": "2026-12-03", "status": "PENDING", "ret_cons": None, "bench_ew": None},
        {"rule": "R1C1", "code": "2317", "date": "2026-11-20", "status": "CLOSED", "ret_cons": 5.0, "bench_ew": 1.0},
        {"rule": "R2A", "code": "8054", "date": "2026-12-01", "status": "OPEN", "ret_cons": -2.0, "bench_ew": 0.5},
    ]).to_csv(out / "positions.csv", index=False)


def test_r1c1_only_pending_and_once(tmp_path):
    _setup(tmp_path)
    sent = []
    now = dt.datetime(2026, 12, 3, 15, 50)
    sn.run(tmp_path, now, send=lambda m: sent.append(m) or True, pdf=lambda *a: "L")
    assert len(sent) == 1 and "2330 台積電 收 1,085.00" in sent[0] and "2317" not in sent[0] and "試行" in sent[0]
    sn.run(tmp_path, now, send=lambda m: sent.append(m) or True, pdf=lambda *a: "L")
    assert len(sent) == 1


def test_failed_send_retries_next_time(tmp_path):
    _setup(tmp_path)
    now = dt.datetime(2026, 12, 3, 15, 50)
    sn.run(tmp_path, now, send=lambda m: False, pdf=lambda *a: "L")
    sent = []
    sn.run(tmp_path, now, send=lambda m: sent.append(m) or True, pdf=lambda *a: "L")
    assert len(sent) == 1


def test_due_week():
    fri, mon, sat = dt.date(2026, 12, 4), dt.date(2026, 12, 7), dt.date(2026, 12, 5)
    assert sn.due_week(fri, "") == "2026-W49" and sn.due_week(fri, "2026-W49") is None
    assert sn.due_week(mon, "2026-W48") == "2026-W49" and sn.due_week(mon, "2026-W49") is None
    assert sn.due_week(sat, "") is None and sn.due_week(mon, "") is None


def test_weekly_and_watchlist(tmp_path):
    _setup(tmp_path)
    pd.DataFrame([{"source": "我的觀察", "code": "2454", "date": "2026-12-01", "name": "聯發科", "note": "杯柄",
                   "status": "OPEN", "entry_date": "2026-12-02", "entry_price": 1500.0, "ret5": 3.0, "ret10": None,
                   "ret20": None, "bench20": None, "r40_status": "OPEN", "r40_ret_cons": None, "r40_reason": None}]
                 ).to_csv(tmp_path / "ext_positions.csv", index=False)
    pd.DataFrame([{"date": "2026-12-02", "close": 41000, "w_0050": 0, "w_l2": 0, "w_cash": 1, "change": False,
                   "reason": None, "vol20": 60, "trade_date": None, "gap_open_vs_close": None},
                  {"date": "2026-12-03", "close": 44300, "w_0050": 0, "w_l2": 1, "w_cash": 0, "change": True,
                   "reason": "站回 EMA60 以上 2%，B 買回", "vol20": 60, "trade_date": "2026-12-04",
                   "gap_open_vs_close": 0.5}]).to_csv(tmp_path / "index_log.csv", index=False)
    (tmp_path / "watchlist_raw.json").write_text(json.dumps({"id": "x", "link": "https://sheet", "created": True}))
    (tmp_path / "summary.md").write_text("# 影子掃描成績單\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    sent = []
    done = sn.run(tmp_path, dt.datetime(2026, 12, 4, 15, 50), send=lambda m: sent.append(m) or True,
                  pdf=lambda out, w, parent: f"PDF-{w}")
    assert done[0] == "watchlist" and "https://sheet" in sent[0]
    wk = sent[-1]
    assert "影子週報｜11/30～12/4" in wk and "PDF-2026-W49" in wk and "・我的觀察\n　本週新增 1" in wk
    assert "・12/3 調整\n　0050 0%｜正2 100%" in wk and "R2A 低檔爆量（大盤偏弱）\n　本週新增 1 筆" in wk
    assert "\n\n\n" not in wk
    assert (tmp_path / "weekly_sent.txt").read_text() == "2026-W49"
    html = sn.weekly_html(tmp_path, "2026-W49")
    assert "<table>" in html and "聯發科" in html and "站回 EMA60" in html and "nan" not in html
