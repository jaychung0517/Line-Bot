import numpy as np
import pandas as pd

from research_v2.shadow.rules import frames_to_panel
from research_v2.shadow.testkit import dates, frame
from research_v2.shadow.track import update_positions

N = 80
T = 40


def setup(closes, opens=None, lows=None, adj=None, n=N):
    d = dates(n)
    f = frame(closes, d)
    if opens is not None:
        f["Open"] = opens
        f["High"] = np.maximum(f["High"], f["Open"])
        f["Low"] = np.minimum(f["Low"], f["Open"])
    if lows is not None:
        f["Low"] = lows
    if adj is not None:
        f["Adj Close"] = adj
    panel = frames_to_panel({"1101.TW": f})
    tx = pd.DataFrame({"date": d.strftime("%Y-%m-%d"), "close": 20000.0})
    sig_date = d[T].strftime("%Y-%m-%d")
    return panel, tx, sig_date


def sig(rule, date, t_close):
    return pd.DataFrame([{"rule": rule, "code": "1101", "date": date, "t_close": t_close}])


def test_r1c1_gap_up_no_entry():
    c = np.full(N, 50.0)
    o = c.copy(); o[T + 1] = 51.0
    panel, tx, sd = setup(c, opens=o)
    p = update_positions(sig("R1C1", sd, 50.0), panel, tx, None)
    assert p.iloc[0]["status"] == "NO_ENTRY_GAP"


def test_r2_limit_fill_at_tclose_then_closed_after_30():
    c = np.full(N, 50.0); c[T + 1:] = 52.0
    o = c.copy(); o[T + 1] = 51.0
    lows = np.minimum(o, c) * 0.997; lows[T + 1] = 49.95
    panel, tx, sd = setup(c, opens=o, lows=lows)
    p = update_positions(sig("R2A", sd, 50.0), panel, tx, None).iloc[0]
    assert p["status"] == "CLOSED" and np.isclose(p["entry_price"], 50.0) and p["days"] == 30
    assert p["exit_reason"] == "HOLD" and p["ret_main"] > 3.5


def test_pending_without_next_day():
    c = np.full(T + 1, 50.0)
    panel, tx, sd = setup(c, n=T + 1)
    p = update_positions(sig("R2B", sd, 50.0), panel, tx, None)
    assert p.iloc[0]["status"] == "PENDING"


def test_open_position_marked_to_market():
    c = np.full(T + 11, 50.0); c[T + 1:] = 54.0
    o = c.copy(); o[T + 1] = 50.0                      # 隔天開平盤，限價成交
    panel, tx, sd = setup(c, opens=o, n=T + 11)
    p = update_positions(sig("R2B", sd, 50.0), panel, tx, None).iloc[0]
    assert p["status"] == "OPEN" and p["days"] == 10 and p["ret_main"] > 7


def test_ex_dividend_no_false_stop():
    c = np.full(N, 100.0); c[T + 5:] = 88.0          # 除息 12 元
    adj = c.copy(); adj[:T + 5] = 88.0                  # 還原後無跌幅
    panel, tx, sd = setup(c, adj=adj)
    p = update_positions(sig("R1C1", sd, 100.0), panel, tx, None).iloc[0]
    assert p["exit_reason"] != "STOP" and p["exit_reason"] != "STOP_GAP_OPEN"
