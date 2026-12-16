import numpy as np
import pandas as pd
import pytest

from research_ema.engine import confirmations, flips, special_ema


def test_special_ema_equals_standard_2n_minus_1():
    x = np.array([100, 102, 101, 105, 103, 108, 107, 110, 109, 112.0])
    assert np.allclose(special_ema(x, 67), pd.Series(x).ewm(span=133, adjust=False).mean())
    assert special_ema(x, 67)[1] == pytest.approx(100.029851, abs=1e-6)


def test_confirmations_single_3pct_and_two_bar_1pct():
    e = np.full(4, 100.0)
    bull, bear = confirmations(np.array([103.0, 101.5, 101.0, 100.5]), e)
    assert bull.tolist() == [True, True, True, False]
    bull, bear = confirmations(np.array([99.5, 99.0, 98.9, 96.9]), e)
    assert bear.tolist() == [False, False, True, True]


def test_confirmations_first_bar_single_1pct_not_enough():
    bull, bear = confirmations(np.array([101.5]), np.array([100.0]))
    assert bull.tolist() == [False] and bear.tolist() == [False]


def test_flips_only_on_state_change_and_after_start():
    bull = np.array([1, 0, 1, 0, 0, 0], bool)
    bear = np.array([0, 0, 0, 1, 1, 0], bool)
    assert flips(bull, bear, start=0).tolist() == [1, 0, 0, -1, 0, 0]
    assert flips(bull, bear, start=1).tolist() == [0, 0, 0, -1, 0, 0]


# ---------------- Task 2: single-instrument two-leg simulator ----------------
from research_ema import engine
from research_ema.engine import Bars, Costs, Rules, giveback_ratio, simulate

FLAT = Rules(cash_rate=0.0, price_limit=False)
NOCOST = Costs(fee=0.0)


def mk(rows, can_enter=None, roll=None):
    a = np.array([(r, r, r, r) if np.isscalar(r) else r for r in rows], float)
    n = len(a)
    return Bars(date=np.array([f"d{i:03d}" for i in range(n)]), o=a[:, 0], h=a[:, 1], l=a[:, 2], c=a[:, 3],
                sc=a[:, 3], sh=a[:, 1], sl=a[:, 2], tick=np.full(n, 0.01),
                can_enter=np.ones(n, bool) if can_enter is None else np.asarray(can_enter, bool),
                roll=np.zeros(n, bool) if roll is None else np.asarray(roll, bool))


@pytest.fixture
def ema100(monkeypatch):
    monkeypatch.setattr(engine, "special_ema", lambda x, n=23: np.full(len(x), 100.0))


def run(rows, rules=FLAT, costs=NOCOST, **kw):
    eq, inm, tr = simulate(mk(rows, **kw), 0, rules, costs)
    return eq, inm, pd.DataFrame(tr)


BULL4 = [100, 100, 100, (103.5, 103.5, 103.5, 103.5)]          # bar 3 close +3.5% → bull flip
TRAIL = BULL4 + [100, (110, 130, 110, 128), (125, 126, 120, 121.5), 121.5]


def test_giveback_ratio_steps():
    assert giveback_ratio(0.15, "step") == 0.30 and giveback_ratio(0.22, "step") == 0.25
    assert giveback_ratio(0.30, "step") == 0.20 and giveback_ratio(0.30, "base") == 0.30


def test_flip_long_enters_both_legs_next_open(ema100):
    eq, inm, tr = run(BULL4 + [104, 104])
    assert len(tr) == 2 and set(tr["leg"]) == {"hold", "swing"}
    assert (tr["entry_date"] == "d004").all() and (tr["entry_px"] == 104).all()
    assert (tr["side"] == 1).all() and (tr["kind"] == "first").all() and (tr["reason"] == "end").all()
    assert inm.tolist() == [False] * 4 + [True, True] and eq[-1] == pytest.approx(1.0)


def test_trail_exit_base_30pct(ema100):
    _, _, tr = run(TRAIL)
    sw = tr[tr["leg"] == "swing"].iloc[0]
    assert sw["reason"] == "trail" and sw["exit_px"] == pytest.approx(121.0) and sw["exit_date"] == "d006"
    assert sw["net_pct"] == pytest.approx(21.0)
    hold = tr[tr["leg"] == "hold"].iloc[0]
    assert hold["reason"] == "end" and hold["net_pct"] == pytest.approx(21.5)


BEAR4 = [100, 100, 100, (96.5, 96.5, 96.5, 96.5)]              # bar 3 close -3.5% → bear flip


def test_short_trail_exit_base_30pct_locks_profit_below_entry(ema100):
    _, _, tr = run(BEAR4 + [100, (90, 90, 70, 72), (75, 80, 74, 78.5), 78.5])
    sw = tr[tr["leg"] == "swing"].iloc[0]
    assert sw["side"] == -1 and sw["reason"] == "trail" and sw["exit_date"] == "d006"
    assert sw["exit_px"] == pytest.approx(79.0) and sw["net_pct"] == pytest.approx(21.0)
    hold = tr[tr["leg"] == "hold"].iloc[0]
    assert hold["reason"] == "end" and hold["net_pct"] == pytest.approx(21.5)


def test_short_trail_gap_up_exits_at_open(ema100):
    _, _, tr = run(BEAR4 + [100, (90, 90, 70, 72), (85, 86, 84, 85), 85])
    sw = tr[tr["leg"] == "swing"].iloc[0]
    assert sw["reason"] == "trail" and sw["exit_px"] == pytest.approx(85.0)


def test_trail_exit_step_at_124(ema100):
    _, _, tr = run(TRAIL, rules=Rules(cash_rate=0.0, price_limit=False, giveback="step"))
    assert tr[tr["leg"] == "swing"].iloc[0]["exit_px"] == pytest.approx(124.0)


def test_trail_gap_down_exits_at_open(ema100):
    _, _, tr = run(BULL4 + [100, (110, 130, 110, 128), (115, 116, 114, 115), 115])
    sw = tr[tr["leg"] == "swing"].iloc[0]
    assert sw["reason"] == "trail" and sw["exit_px"] == pytest.approx(115.0)


def test_activation_day_cannot_exit(ema100):
    _, _, tr = run(BULL4 + [100, (106, 111, 105, 106), 106, 106])
    sw = tr[tr["leg"] == "swing"].iloc[0]
    assert sw["exit_date"] == "d006" and sw["exit_px"] == pytest.approx(106.0) and sw["reason"] == "trail"


def test_reentry_after_pullback_then_close_above_2pct(ema100):
    _, _, tr = run(TRAIL[:-1] + [(110, 111, 100.5, 105), (105, 106, 104, 105), 106, 106])
    sw = tr[tr["leg"] == "swing"].reset_index(drop=True)
    assert sw["kind"].tolist() == ["first", "reentry"]
    assert sw.loc[1, "entry_date"] == "d009" and sw.loc[1, "entry_px"] == 106 and sw.loc[1, "reason"] == "end"


def test_no_reentry_if_trigger_same_bar_as_pullback(ema100):
    _, _, tr = run(TRAIL[:-1] + [(110, 111, 100.5, 105), (105, 105, 99.5, 99.5), 99.5])
    assert (tr["leg"] == "swing").sum() == 1


@pytest.mark.parametrize("mode,n", [("both", 4), ("long", 2)])
def test_opposite_flip_exits_both_and_reverses_in_both_mode(ema100, mode, n):
    eq, _, tr = run(BULL4 + [104, 96, 95, 95], rules=Rules(mode=mode, cash_rate=0.0, price_limit=False))
    assert len(tr) == n
    longs = tr[tr["side"] == 1]
    assert (longs["reason"] == "flip").all() and (longs["exit_px"] == 95).all() and (longs["exit_date"] == "d006").all()
    if mode == "both":
        shorts = tr[tr["side"] == -1]
        assert (shorts["entry_px"] == 95).all() and (shorts["entry_date"] == "d006").all()


def test_short_only_mode_ignores_bull_entries(ema100):
    _, _, tr = run(BULL4 + [104, 96, 95, 95], rules=Rules(mode="short", cash_rate=0.0, price_limit=False))
    assert len(tr) == 2 and (tr["side"] == -1).all() and (tr["entry_px"] == 95).all()


def test_limit_up_open_blocks_buy_and_carries_over(ema100):
    _, _, tr = run(BULL4 + [113.85, 114, 114], rules=Rules(cash_rate=0.0))
    assert (tr["entry_date"] == "d005").all() and (tr["entry_px"] == 114).all()


def test_pending_replaced_by_opposite_flip(ema100):
    _, _, tr = run(BULL4 + [(113.85, 113.85, 96, 96), 95, 95], rules=Rules(mode="long", cash_rate=0.0))
    assert len(tr) == 0


def test_trail_exit_then_flip_same_day(ema100):
    _, _, tr = run(BULL4 + [100, (110, 130, 110, 128), (125, 126, 96, 96), 95, 95],
                   rules=Rules(mode="long", cash_rate=0.0, price_limit=False))
    assert len(tr) == 2
    sw, hold = tr[tr["leg"] == "swing"].iloc[0], tr[tr["leg"] == "hold"].iloc[0]
    assert sw["reason"] == "trail" and sw["exit_px"] == pytest.approx(121.0)
    assert hold["reason"] == "flip" and hold["exit_date"] == "d007" and hold["exit_px"] == 95


def test_short_loss_beyond_equity_recorded(ema100):
    eq, _, tr = run([100, 100, 100, 96.5, 96, (200, 250, 200, 250), 260, 260],
                    rules=Rules(mode="short", cash_rate=0.0, price_limit=False))
    assert len(tr) == 2 and (tr["reason"] == "flip").all()
    assert tr["net_pct"].tolist() == pytest.approx([(96 - 260) / 96 * 100] * 2)
    assert eq[-1] == pytest.approx(1 + (96 - 260) / 96)


def test_close_at_end(ema100):
    _, _, tr = run(BULL4 + [100, 100], costs=Costs(fee=0.001))
    assert (tr["reason"] == "end").all() and (tr["exit_date"] == "d005").all()
    assert tr["net_pct"].tolist() == pytest.approx([-0.2, -0.2])


def test_costs_long_round_trip(ema100):
    _, _, tr = run(BULL4 + [100, 110], costs=Costs(fee=0.001, sell_tax=0.003))
    # notional = leg equity; entry cost fee×notional; exit cost (fee+tax)×exit notional
    assert tr["net_pct"].tolist() == pytest.approx([(0.999 + 0.1 - 1.1 * 0.004 - 1) * 100] * 2)


def test_short_entry_pays_tax_and_borrow(ema100):
    _, _, tr = run([100, 100, 100, 96.5, 96, 96], rules=Rules(mode="short", cash_rate=0.0, price_limit=False),
                   costs=Costs(fee=0.001, sell_tax=0.003, borrow=0.0008))
    assert tr["net_pct"].tolist() == pytest.approx([-0.58, -0.58])


def test_slippage_ticks(ema100):
    _, _, tr = run(BULL4 + [100, 110], costs=Costs(fee=0.0, slip_ticks=1))
    # buy 100.01, sell 109.99
    assert tr["net_pct"].tolist() == pytest.approx([(109.99 - 100.01) / 100.01 * 100] * 2)


def test_tx_roll_cost_and_margin_interest(ema100):
    r = 0.0252
    eq, _, tr = run(BULL4 + [100, 100, 100], roll=[0, 0, 0, 0, 0, 1, 0],
                    rules=Rules(cash_rate=r, price_limit=False, margin_interest=True), costs=Costs(fee=0.0, fut=0.0001))
    leg = 0.5 * (1 + r / 252) ** 4                      # bars 1–4 flat interest
    leg -= leg * 0.0001                                 # entry
    units = 0.5 * (1 + r / 252) ** 4 / 100
    leg = leg * (1 + r / 252) - 2 * 0.0001 * units * 100   # bar 5 interest + roll
    leg = leg * (1 + r / 252) - 0.0001 * units * 100       # bar 6 interest + exit
    assert eq[-1] == pytest.approx(2 * leg)


def test_liquidity_blocks_entry_but_not_exit(ema100):
    rows = BULL4 + [104, 96, 96, 104, 104]
    _, _, tr = run(rows, rules=Rules(mode="long", cash_rate=0.0, price_limit=False),
                   can_enter=[1, 1, 1, 1, 1, 0, 1, 0, 1])
    assert len(tr) == 2 and (tr["reason"] == "flip").all() and (tr["exit_date"] == "d006").all()


def test_idle_cash_interest(ema100):
    eq, _, tr = run([100] * 253, rules=Rules(cash_rate=0.01, price_limit=False))
    assert len(tr) == 0 and eq[-1] == pytest.approx((1 + 0.01 / 252) ** 252)


# ---------------- Task 3: metrics and buy-and-hold ----------------
from research_ema.engine import buy_hold, curve_metrics, trade_stats, yearly_returns


def test_curve_metrics_cagr_mdd():
    d = np.array(["2020-01-01", "2020-05-01", "2020-09-01", "2021-01-01"])
    m = curve_metrics(d, np.array([1, 1.2, 0.9, 1.21]), np.array([0, 1, 1, 0], bool))
    cagr = 1.21 ** (365.25 / 366) - 1
    assert m["cagr"] == pytest.approx(cagr) and m["mdd"] == pytest.approx(-0.25)
    assert m["mar"] == pytest.approx(cagr / 0.25) and m["final"] == pytest.approx(1.21)
    assert m["exposure"] == pytest.approx(0.5) and m["years"] == pytest.approx(366 / 365.25)


def test_curve_metrics_negative_final_equity():
    m = curve_metrics(np.array(["2020-01-01", "2021-01-01"]), np.array([1.0, -0.2]))
    assert m["cagr"] == -1.0 and np.isnan(m["exposure"])


def test_yearly_returns_chain():
    d = np.array(["2019-12-31", "2020-06-30", "2020-12-31", "2021-06-30"])
    y = yearly_returns(d, np.array([1.0, 1.1, 1.2, 0.9]))
    assert y == pytest.approx({"2019": 0.0, "2020": 0.2, "2021": -0.25})


def test_trade_stats_pf_payoff():
    s = trade_stats(pd.DataFrame({"net_pct": [10, -5, 20, -5], "bars": [1, 2, 3, 4]}))
    assert s["n"] == 4 and s["win"] == 0.5 and s["mean"] == 5 and s["median"] == 2.5
    assert s["payoff"] == pytest.approx(3) and s["pf"] == pytest.approx(3) and s["bars"] == 2.5


def test_trade_stats_empty():
    s = trade_stats(pd.DataFrame({"net_pct": [], "bars": []}))
    assert s["n"] == 0 and np.isnan(s["mean"])


def test_buy_hold_costs():
    eq = buy_hold(mk([100, 100, 110]), 0, Costs(fee=0.001, sell_tax=0.003))
    assert eq.tolist() == pytest.approx([1.0, 0.999, 0.999 + 0.1 - 1.1 * 0.004])
