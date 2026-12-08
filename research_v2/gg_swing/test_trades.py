import numpy as np
import pytest

from research_v2.gg_swing import trades as T


def path(post, pre=30, base=100.0):
    """訊號日 i = pre−1，收盤 base；之後依 post（每日 (開, 高, 低, 收)）。"""
    O = [base] * pre
    H = [base * 1.005] * pre
    L = [base * 0.995] * pre
    C = [base] * pre
    for o, h, l, c in post:
        O.append(o); H.append(h); L.append(l); C.append(c)
    O, H, L, C = (np.array(x, float) for x in (O, H, L, C))
    return O, H, L, C, pre - 1


def flat_ema(C, v=None):
    x = np.full(len(C), 95.0 if v is None else v)
    return {9: x.copy(), 10: x.copy(), 21: x.copy()}


def run(post, exit_id="X0", stop=95.0, pivot=99.0, ema=None, entry=None):
    O, H, L, C, i = path(post)
    entry = O[i + 1] if entry is None else entry
    R = entry - stop
    res = T.simulate(O, H, L, C, ema or flat_ema(C), i, entry, stop, R, pivot, exit_id)
    return res, entry, R


@pytest.mark.parametrize("o,l,mode,status,px", [
    (100.5, 100.0, "L", "OK", 100.5),
    (102.0, 100.8, "L", "OK", 101.0),
    (102.0, 101.5, "L", "NOT_FILLED", None),
    (103.5, 100.0, "L", "GAP_SKIP", None),
    (109.6, 109.0, "L", "LIMIT_UP_OPEN", None),
    (105.0, 104.0, "O8", "OK", 105.0),
    (108.5, 104.0, "O8", "GAP_SKIP", None),
    (109.6, 104.0, "O8", "LIMIT_UP_OPEN", None),
])
def test_fill_entry(o, l, mode, status, px):
    O, H, L, C, i = path([(o, o + 1, l, o)])
    st, p = T.fill_entry(O, H, L, C, i, mode)
    assert st == status and (p == pytest.approx(px) if px else p is None)


def test_plan_stop():
    assert T.plan_stop(100, 91)[0] is None                       # 9% > 8%
    stop, R, note = T.plan_stop(100, 99.5)                        # 0.5% < 1.5% → 98.5
    assert stop == pytest.approx(98.5) and note == "STOP_WIDENED"
    stop, R, _ = T.plan_stop(50, 46.5)
    assert R == pytest.approx(3.5 + 50 * 0.00785)                 # 規格範例：3.5 + 0.39


def test_stop_intraday_and_gap_down():
    res, _, _ = run([(100, 101, 99, 100), (99, 99.5, 94, 96)])
    assert res["fills"] == [(31, 1.0, 95.0, "STOP")]
    res, _, _ = run([(100, 101, 99, 100), (93, 94, 92, 93)])
    assert res["fills"][0][2] == 93 and res["fills"][0][3] == "STOP"


def test_stop_beats_target_same_day():
    res, _, _ = run([(100, 111, 94, 100)])
    assert res["fills"] == [(30, 1.0, 95.0, "STOP")]


def test_x0_target_then_ema21_trail():
    post = [(100, 101, 99.5, 100.5), (100.5, 110.5, 100.4, 109)] + [(109, 109.5, 108, 108.5)] * 3
    post += [(108, 108, 105, 105)]                # 收盤跌破 EMA21（設 106）
    post += [(104, 104, 103, 103.5)]
    ema = {9: np.full(60, 95.0), 10: np.full(60, 95.0), 21: np.full(60, 106.0)}
    O, H, L, C, i = path(post)
    ema[21][: i + 4] = 95.0                       # 前幾日 EMA21 在下方
    res = T.simulate(O, H, L, C, ema, i, 100.0, 95.0, 5.0, 99.0, "X0")
    assert res["fills"][0] == (31, pytest.approx(1 / 3), 110.0, "TARGET_2R")
    assert res["fills"][1][0] == 36 and res["fills"][1][2] == 104 and res["fills"][1][3] == "TRAIL_EMA21"
    assert sum(f for _, f, _, _ in res["fills"]) == pytest.approx(1.0)


def test_x3_sells_all_at_target():
    res, _, _ = run([(100, 101, 99.5, 100.5), (100.5, 110.5, 100.4, 109)], exit_id="X3")
    assert res["fills"] == [(31, 1.0, 110.0, "TARGET_2R")]


def test_breakeven_after_target():
    post = [(100, 110.5, 99.5, 108), (108, 108.5, 100.2, 101), (101, 101, 99, 100)]
    res, _, _ = run(post, exit_id="X5")
    be = 100 * (1 + T.COST_SPEC.round_trip)
    assert res["fills"][0][3] == "TARGET_2R"
    assert res["fills"][1] == (31, pytest.approx(2 / 3), pytest.approx(be), "STOP")


def test_breakout_fail_next_open():
    post = [(100, 100.5, 96.5, 97), (97.5, 98, 97, 97.5)]   # 第 1 日收盤 < 99 × 0.98
    res, _, _ = run(post)
    assert res["fills"] == [(31, 1.0, 97.5, "BREAKOUT_FAIL")]


def test_time_stop_day5():
    post = [(100, 102, 99.5, 101)] * 6
    res, _, _ = run(post, exit_id="X5")
    assert res["fills"] == [(34, 1.0, 101.0, "TIME_STOP")]


def test_no_time_stop_after_1r_and_max_hold():
    post = [(100, 106, 99.5, 101)] + [(101, 102, 100, 101)] * 20
    res, _, _ = run(post, exit_id="X5")
    assert res["fills"] == [(44, 1.0, 101.0, "MAX_HOLD")]     # 第 15 日 = 30 + 14


def test_extended_sells_third_next_open():
    post = [(100, 110.5, 99.5, 110)] + [(110, 112, 109, 111)] + [(112, 113, 111, 112)] * 3
    ema = {9: np.full(60, 95.0), 10: np.full(60, 95.0), 21: np.full(60, 90.0)}
    res, _, _ = run(post, ema=ema)
    assert res["fills"][0][3] == "TARGET_2R"
    assert res["fills"][1] == (31, pytest.approx(1 / 3), 110.0, "EXTENDED")


def test_locked_limit_down_defers_stop():
    post = [(100, 101, 99.5, 100), (90, 90, 90, 90), (91, 92, 88, 89)]
    res, _, _ = run(post)
    assert res["fills"] == [(32, 1.0, 91.0, "STOP_LOCKED")]   # 跌停鎖死賣不掉，隔日開盤出


def test_x1_ignores_ema_before_target():
    post = [(100, 101, 99.5, 100.5)] * 2 + [(100.5, 106, 100, 101)] + [(101, 102, 100, 100.5)] * 2
    ema = {9: np.full(60, 102.0), 10: np.full(60, 102.0), 21: np.full(60, 102.0)}
    r0, _, _ = run(post, exit_id="X0", ema=ema)
    r1, _, _ = run(post, exit_id="X1", ema=ema)
    assert r0["fills"][0][3] == "TRAIL_EMA21"
    assert r1["status"] == "OPEN_END"


def test_net_result():
    ret, r = T.net_result(100, [(1, 1.0, 110, "X")], 5.0, T.COST_MAIN)
    buy = 100 * (1 + T.COST_MAIN.fee)
    got = 110 * (1 - T.COST_MAIN.fee - T.COST_MAIN.tax)
    assert ret == pytest.approx(got / buy - 1) and r == pytest.approx((got - buy) / 5)
