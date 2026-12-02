import numpy as np
import pandas as pd

from research_v2.mainline.conftest_helpers import bars
from research_v2.mainline.events import prepare_panel
from research_v2.mainline.exits import COST_CONS, COST_MAIN, EXIT_IDS, entry_status, simulate_all
from research_v2.mainline.features import pit_adjusted

I = 150


def base(n=I + 45, px=100.0):
    O = np.full(n, px); H = O + 0.5; L = O - 0.5; C = O.copy()
    return O, H, L, C


def get(res, xid):
    return next(r for r in res if r["exit_id"] == xid)


def net(buy, sell, fee=0.000399, tax=0.003):
    return (sell * (1 - fee - tax) - buy * (1 + fee)) / (buy * (1 + fee)) * 100


def test_exit_ids_count():
    assert len(EXIT_IDS) == 36 and len(set(EXIT_IDS)) == 36


def test_fixed_hold_net_pct():
    O, H, L, C = base()
    C[I + 5] = 110.0; H[I + 5] = 110.5
    r = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "H5")
    assert np.isclose(r["net_pct"], net(100, 110)) and r["days"] == 5


def test_gap_through_stop_fills_at_open():
    O, H, L, C = base()
    O[I + 3], H[I + 3], L[I + 3], C[I + 3] = 90.0, 91.0, 89.0, 90.0
    r = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "SL7_TPNONE")
    assert np.isclose(r["net_pct"], net(100, 90)) and r["reason"] == "STOP_GAP_OPEN"


def test_same_day_stop_and_target_is_stop():
    O, H, L, C = base()
    H[I + 2], L[I + 2] = 111.0, 92.0
    r = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "SL7_TP10")
    assert np.isclose(r["net_pct"], net(100, 93)) and r["reason"] == "STOP"


def test_limit_down_locked_defers_exit():
    O, H, L, C = base()
    O[I + 2] = H[I + 2] = L[I + 2] = C[I + 2] = 90.0  # 一價跌停鎖死
    O[I + 3], H[I + 3], L[I + 3], C[I + 3] = 88.0, 89.0, 87.0, 88.0
    r = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "SL7_TPNONE")
    assert np.isclose(r["net_pct"], net(100, 88)) and r["days"] == 3


def test_time_stop_day4_open():
    O, H, L, C = base()
    O[I + 4] = 101.0; H[I + 4] = 101.5
    r = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "TS3_SL7_TP15")
    assert np.isclose(r["net_pct"], net(100, 101)) and r["days"] == 4 and r["reason"] == "TIME_STOP"


def test_conservative_costs_lower():
    O, H, L, C = base()
    C[I + 5] = 110.0; H[I + 5] = 110.5
    a = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "H5")["net_pct"]
    b = get(simulate_all(O, H, L, C, I, COST_CONS, tick=0.5), "H5")["net_pct"]
    assert b < a and np.isclose(b, net(100.5, 109.5, fee=0.001425))


def test_entry_limit_up_open_no_fill():
    O, H, L, C = base()
    O[I + 1] = H[I + 1] = 110.0
    assert entry_status(O, H, L, C, I) == "LIMIT_UP_OPEN"
    assert entry_status(*base(), I) == "OK"


def test_ex_dividend_no_false_stop():
    n = I + 45
    c = np.full(n, 100.0)
    c[I + 3:] = 92.0  # 除息 8 元：原始價跌 8%
    df = bars("2412", c, highs=c + 0.5, lows=c - 0.5)
    f = pd.DataFrame({"code": ["2412"], "date": [df.at[I + 3, "date"]], "factor": [0.92]})
    df = df.merge(f, on=["code", "date"], how="left"); df["factor"] = df["factor"].fillna(1.0)
    a = pit_adjusted(prepare_panel(df, None))
    O, H, L, C = (a["a_" + k].to_numpy() for k in ("open", "high", "low", "close"))
    r = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "SL7_TPNONE")
    assert r["reason"] == "MAX_HOLD" and abs(r["net_pct"]) < 0.5


def test_ema_trail_exit_next_open():
    O, H, L, C = base()
    C[I + 6] = 95.0; L[I + 6] = 94.5  # 收盤跌破 EMA5
    O[I + 7] = 96.0
    r = get(simulate_all(O, H, L, C, I, COST_MAIN, tick=0.5), "EMA5X")
    assert r["days"] == 7 and np.isclose(r["net_pct"], net(100, 96))


def test_all_ids_returned_on_random_walk():
    r = np.random.default_rng(3)
    c = 50 * np.exp(np.cumsum(r.normal(0.001, 0.02, I + 45)))
    o = c * (1 + r.normal(0, 0.005, len(c)))
    h, l = np.maximum(o, c) * 1.01, np.minimum(o, c) * 0.99
    res = simulate_all(o, h, l, c, I, COST_MAIN, tick=0.05)
    assert [x["exit_id"] for x in res] == EXIT_IDS
    ok = [x for x in res if x["status"] == "OK"]
    assert len(ok) >= 23 and all(np.isfinite(x["net_pct"]) and 1 <= x["days"] <= 45 for x in ok)


# ---- 第二輪：波段出場與限價進場 ----
from research_v2.mainline.exits import SWING_IDS, entry_price, net_pct, simulate_swing  # noqa: E402


def base2(n=I + 70, px=100.0):
    return base(n, px)


def sw(O, H, L, C, xid, entry=100.0):
    return get(simulate_swing(O, H, L, C, I, COST_MAIN, 0.5, entry=entry), xid)


def test_swing_ids():
    assert len(SWING_IDS) == 11 and len(set(SWING_IDS)) == 11


def test_limit_tc_fills_at_tclose_when_low_touches():
    O, H, L, C = base2()
    O[I + 1], H[I + 1], L[I + 1] = 102.0, 102.5, 100.0
    assert entry_price(O, H, L, C, I, "LIMIT_TC") == ("OK", 100.0)


def test_limit_tc_no_fill():
    O, H, L, C = base2()
    O[I + 1], H[I + 1], L[I + 1] = 102.0, 102.5, 100.5
    assert entry_price(O, H, L, C, I, "LIMIT_TC")[0] == "NO_FILL"


def test_limit_tc_open_below():
    O, H, L, C = base2()
    O[I + 1], L[I + 1] = 99.0, 98.5
    assert entry_price(O, H, L, C, I, "LIMIT_TC") == ("OK", 99.0)


def test_h40_and_max_hold_60():
    O, H, L, C = base2()
    assert sw(O, H, L, C, "H40")["days"] == 40
    r = sw(O, H, L, C, "SL10_TPNONE")
    assert r["days"] == 60 and r["reason"] == "MAX_HOLD"


def test_trail10():
    O, H, L, C = base2()
    up = np.linspace(100, 130, 10)
    C[I + 1:I + 11] = up; O[I + 2:I + 11] = up[:-1]; H[I + 1:I + 11] = up + 0.5; L[I + 1:I + 11] = up - 0.5
    C[I + 11], H[I + 11], L[I + 11], O[I + 11] = 116.0, 130.0, 115.5, 129.0
    O[I + 12], H[I + 12], L[I + 12], C[I + 12] = 115.0, 115.5, 114.5, 115.0
    r = sw(O, H, L, C, "TRAIL10")
    assert r["days"] == 12 and np.isclose(r["net_pct"], net(100, 115))


def test_half20_same_day_stop_first():
    O, H, L, C = base2()
    H[I + 2], L[I + 2] = 121.0, 89.0
    r = sw(O, H, L, C, "HALF20_EMA20")
    assert np.isclose(r["net_pct"], net(100, 90)) and r["reason"] == "STOP"


def test_half20_partial_then_ema():
    O, H, L, C = base2()
    C[I + 3:I + 10] = 125.0; O[I + 3:I + 10] = 121.0; H[I + 3:I + 10] = 125.5; L[I + 3:I + 10] = 120.5
    O[I + 3], L[I + 3] = 119.0, 118.5  # 第 3 日盤中才到 +20%
    C[I + 10], O[I + 10], H[I + 10], L[I + 10] = 100.0, 124.0, 124.5, 99.5
    O[I + 11], H[I + 11], L[I + 11], C[I + 11] = 101.0, 101.5, 100.5, 101.0
    r = sw(O, H, L, C, "HALF20_EMA20")
    want = net_pct(100.0, [(0.5, 120.0), (0.5, 101.0)], COST_MAIN, 0.5)
    assert r["days"] == 11 and np.isclose(r["net_pct"], want)


def test_nan_day_defers_exit():
    O, H, L, C = base2()
    O[I + 20] = H[I + 20] = L[I + 20] = C[I + 20] = np.nan
    O[I + 21] = 103.0; H[I + 21] = 103.5
    r = sw(O, H, L, C, "H20")
    assert r["days"] == 21 and np.isclose(r["net_pct"], net(100, 103))
