"""Offline V1.3 wave-target exit hypothesis regression tests, no market calls."""
from dataclasses import replace
import pytest
from research_backtest import v13_wave_target_then_ema as m
from research_backtest.v13_structural_dynamic_r_engine import Entry


def b(i, hi, op=None, lo=94, cl=None, ema5=None, ema10=None, **kw):
    op = 95 if op is None else op
    cl = min(hi, op) if cl is None else cl
    return m.Bar(date=f"2026-10-{i:02d}", open=op, high=hi,
                 low=lo, close=cl, ema5=ema5, ema10=ema10, **kw)


def history(older=120, recent=110):
    # Two confirmed strict 2-left/2-right pivots at day 3 and day 7.
    highs = [96, 97, older, 98, 97, 96, recent, 96, 95, 100]
    return [b(i+1, hi, op=95, lo=90, cl=95) for i, hi in enumerate(highs)]


def spec():
    return Entry(signal_close=99, signal_high=100, prior_completed_k_low=94,
                 pattern_structural_stop=90, atr14_prior=5)


def future(i, op=99, hi=105, lo=95, cl=102, e5=101, e10=100, **kw):
    return b(i, hi, op=op, lo=lo, cl=cl, ema5=e5, ema10=e10, **kw)


def policy(after, ema=5, first=0, second=0, progress=-100):
    return m.ExitHypothesis(trail_after=after, trail_ema=ema,
                            sell_first=first, sell_second=second,
                            minimum_progress_R=progress)


def test_only_asof_confirmed_pivots_and_chronological_target_order():
    first, second, meta = m.confirmed_wave_targets(history(), 99)
    assert (first, second) == (110, 120)
    assert meta["first_pivot_date"] == "2026-10-07"
    assert meta["second_pivot_date"] == "2026-10-03"
    first, second, meta = m.confirmed_wave_targets(history(103, 110), 99)
    assert first == 110 and second is None
    assert meta["reason"] == "ONLY_FIRST_USABLE"
    assert m.simulate(spec(), history(103, 110), [future(11)],
                      policy("second"))["status"] == "INELIGIBLE_TARGET"
    # Cannot use an unconfirmed T pivot as pre-existing resistance.
    assert m.confirmed_wave_targets(history()[:7], 99)[0] == 120


def test_after_first_delay_ema_vs_immediate_on_identical_bars():
    bars = [future(11, op=99, hi=109, lo=96, cl=104, e5=102),
            future(12, op=104, hi=111, lo=101, cl=109, e5=106),
            future(13, op=108, hi=112, lo=105, cl=110, e5=107)]
    now = m.simulate(spec(), history(), bars, policy("immediate"))
    later = m.simulate(spec(), history(), bars, policy("first"))
    assert now["status"] == "SIMULATED_EXIT"
    assert now["exit_date"] == "2026-10-12" and now["exit_price"] == 102
    assert later["status"] == "SIMULATED_EXIT"
    assert later["exit_date"] == "2026-10-13" and later["exit_price"] == 106
    assert now["net_R"] != later["net_R"]
    assert later["stop_log"][0]["stop_next"] == 90
    assert later["stop_log"][1]["stop_next"] == 106


def test_after_second_only_activates_when_older_overhead_pivot_reached():
    bars = [future(11, hi=111, lo=96, cl=108, e10=104),
            future(12, op=109, hi=121, lo=107, cl=115, e10=111),
            future(13, op=114, hi=115, lo=110, cl=111, e10=110)]
    r = m.simulate(spec(), history(), bars, policy("second", ema=10))
    assert r["target1"] == 110 and r["target2"] == 120
    assert r["stop_log"][0]["first_hit"]
    assert r["stop_log"][0]["stop_next"] == 90
    assert r["stop_log"][1]["second_hit"]
    assert r["stop_log"][1]["stop_next"] == 111
    assert r["exit_date"] == "2026-10-13"
    assert r["exit_price"] == 111


def test_partial_target_sales_cost_once_per_original_fraction_and_remaining_ema():
    bars = [future(11, hi=111, lo=95, cl=108, e5=106),
            future(12, op=109, hi=121, lo=105, cl=114, e5=109),
            future(13, op=112, hi=115, lo=108, cl=110, e5=107)]
    r = m.simulate(spec(), history(), bars,
                   policy("second", first=.25, second=.25))
    assert r["status"] == "SIMULATED_EXIT"
    assert [v["fraction_of_initial"] for v in r["trades"]] == [.25, .25, .5]
    assert [v["price"] for v in r["trades"]] == [110, 120, 109]
    assert r["remaining_fraction"] == 0
    expected = sum((price-99 - .000399*99 - (.000399+.003)*price)*fraction
                   for price, fraction in [(110,.25),(120,.25),(109,.5)]) / 9
    assert r["net_R"] == pytest.approx(expected)


def test_intraday_stop_vs_high_target_is_conservative_no_future_high_credit():
    r = m.simulate(spec(), history(),
                   [future(11, op=99, hi=122, lo=89, cl=110)],
                   policy("second", first=.25, second=.25))
    assert r["status"] == "SIMULATED_EXIT"
    assert r["exit_price"] == 90
    assert len(r["trades"]) == 1
    assert r["trades"][0]["reason"] == "STOP_FIRST_IF_INTRADAY_AMBIGUOUS"


def test_open_marketables_are_before_intraday_stop_and_not_best_gap_price():
    bars = [future(11, hi=107, lo=95, cl=106, e5=102),
            future(12, op=121, hi=122, lo=89, cl=92, e5=110)]
    r = m.simulate(spec(), history(), bars,
                   policy("second", first=.25, second=.25))
    assert [v["price"] for v in r["trades"]] == [110,120,90]
    assert r["trades"][-1]["fraction_of_initial"] == .5
    assert r["exit_price"] == 90


def test_time_exit_next_open_and_right_censor_not_fake_completion():
    bars = [future(11, cl=101, hi=105, e5=99),
            future(12, op=101, hi=105, lo=98, cl=100, e5=99),
            future(13, op=100, hi=104, lo=97, cl=99, e5=98),
            future(14, op=99, hi=122, lo=80, cl=112, e5=104)]
    r = m.simulate(spec(), history(), bars, m.ExitHypothesis(trail_after="never"))
    assert r["exit_date"] == "2026-10-14"
    assert r["exit_price"] == 99
    assert not any(v["reason"].startswith("TARGET") for v in r["trades"])
    c = m.simulate(spec(), history(), bars[:2],
                   policy("second", first=.25, second=.25))
    assert c["status"] == "RIGHT_CENSORED"
    assert c["net_R"] is None


def test_unverified_action_censors_and_ignores_untradeable_target_path():
    bars = [future(11, hi=111, lo=95, cl=108, e5=105),
            future(12, hi=122, lo=90, cl=110, e5=107,
                   unverified_corporate_action=True)]
    r = m.simulate(spec(), history(), bars, policy("first", first=.25))
    assert r["status"] == "RIGHT_CENSORED"
    assert r["net_R"] is None
    assert r["remaining_fraction"] == .75


def test_entry_limits_and_negative_or_overallocated_partials_fail_closed():
    no = m.simulate(spec(), history(), [future(11, op=101, hi=103, lo=100)])
    assert no["status"] == "NO_ENTRY"
    with pytest.raises(ValueError):
        m.validate_policy(policy("first", first=.7, second=.3))
    with pytest.raises(ValueError):
        m.confirmed_wave_targets(list(reversed(history())), 99)
    assert m.EXPLORATORY_ONLY.startswith("NO_PIT")



def e3_be(ema=5, tick=.1):
    """E3 25/25/50 candidate with opt-in per-remaining-share cost break-even."""
    return m.ExitHypothesis(trail_after="second", trail_ema=ema,
                            sell_first=.25, sell_second=.25,
                            minimum_progress_R=-100,
                            breakeven_after_first_partial=True, tick_size=tick)


def test_e3_breakeven_includes_buy_fee_sell_fee_and_standard_sale_tax_tick_up():
    p = e3_be()
    raw = 99 * (1 + p.buy_fee) / (1 - p.sell_fee - p.sell_tax)
    assert raw == pytest.approx(99.3772843896404)
    stop = m.cost_inclusive_breakeven_price(99, p)
    assert stop == 99.4
    assert stop*(1-p.sell_fee-p.sell_tax)-99*(1+p.buy_fee) >= 0
    assert (stop-p.tick_size)*(1-p.sell_fee-p.sell_tax)-99*(1+p.buy_fee) < 0


def test_e3_target1_sells_25pct_then_next_session_remaining_75pct_breakeven():
    bars = [future(11, hi=111, lo=95, cl=108, e5=106),
            future(12, op=105, hi=108, lo=99, cl=104, e5=104)]
    r = m.simulate(spec(), history(), bars, e3_be())
    assert r["status"] == "SIMULATED_EXIT"
    assert r["stop_log"][0]["stop_today"] == 90
    assert r["stop_log"][0]["stop_next"] == 99.4
    assert r["target_provenance"]["E3_cost_breakeven_price"] == 99.4
    assert r["reason"] == "E3_COST_BREAKEVEN_STOP"
    assert [v["fraction_of_initial"] for v in r["trades"]] == [.25,.75]
    assert [v["price"] for v in r["trades"]] == [110, 99.4]
    last = r["trades"][-1]
    assert last["net_cash"] >= 0  # Remainder, not total account cash break-even.
    assert r["net_R"] > 0  # Realized target1 gains coexist with protected remainder.


def test_e3_before_any_first_target_fill_never_raises_stop_to_entry():
    bars = [future(11, hi=108, lo=95, cl=106, e5=105),
            future(12, op=103, hi=108, lo=97, cl=101, e5=102)]
    r = m.simulate(spec(), history(), bars, e3_be())
    assert r["status"] == "RIGHT_CENSORED"
    assert not r["trades"]
    assert all(v["stop_next"] == 90 for v in r["stop_log"])
    assert all(not v["first_partial_assumed_sold"] for v in r["stop_log"])


def test_e3_after_second_target_ema_never_lowers_cost_breakeven():
    bars = [future(11, hi=111, lo=95, cl=108, e5=99),
            future(12, op=108, hi=121, lo=103, cl=111, e5=95),
            future(13, op=108, hi=109, lo=99, cl=104, e5=95)]
    r = m.simulate(spec(), history(), bars, e3_be())
    assert r["status"] == "SIMULATED_EXIT"
    assert [v["fraction_of_initial"] for v in r["trades"]] == [.25,.25,.5]
    assert r["stop_log"][1]["second_hit"]
    assert r["stop_log"][1]["stop_next"] == 99.4
    assert r["exit_price"] == 99.4


def test_e3_after_second_target_higher_ema_moves_stop_further_up():
    bars = [future(11, hi=111, lo=95, cl=108, e5=99),
            future(12, op=108, hi=121, lo=105, cl=115, e5=109),
            future(13, op=113, hi=114, lo=108, cl=110, e5=108)]
    r = m.simulate(spec(), history(), bars, e3_be())
    assert r["stop_log"][0]["stop_next"] == 99.4
    assert r["stop_log"][1]["stop_next"] == 109
    assert r["exit_price"] == 109
    assert r["trades"][-1]["fraction_of_initial"] == .5


def test_e3_gap_below_breakeven_exits_at_real_open_not_at_protected_price():
    bars = [future(11, hi=111, lo=95, cl=108, e5=100),
            future(12, op=98, hi=101, lo=96, cl=98, e5=99)]
    r = m.simulate(spec(), history(), bars, e3_be())
    assert r["status"] == "SIMULATED_EXIT"
    assert r["reason"] == "GAP_THROUGH_STOP_AT_OPEN"
    assert r["exit_price"] == 98
    assert r["trades"][-1]["net_cash"] < 0
    assert r["trades"][-1]["fraction_of_initial"] == .75


def test_e3_first_target_sold_at_open_can_arm_protection_before_intraday_low():
    bars = [future(11, hi=108, lo=95, cl=106, e5=102),
            future(12, op=111, hi=113, lo=99, cl=107, e5=103)]
    r = m.simulate(spec(), history(), bars, e3_be())
    assert r["status"] == "SIMULATED_EXIT"
    assert r["exit_date"] == "2026-10-12"
    assert r["trades"][0]["reason"] == "TARGET1_LIMIT_ASSUMED"
    assert r["trades"][-1]["reason"] == "E3_COST_BREAKEVEN_STOP"
    assert r["exit_price"] == 99.4


def test_e3_intraday_target_and_breakeven_cross_same_bar_does_not_claim_guarantee():
    # High 111 and low 98 can occur in either order; no invented intraday
    # move to breakeven after seeing both, new EOD protection starts NEXT day.
    r = m.simulate(spec(), history(),
                   [future(11, hi=111, lo=98, cl=100, e5=100)], e3_be())
    assert r["status"] == "RIGHT_CENSORED"
    assert r["stop_log"][0]["stop_today"] == 90
    assert r["stop_log"][0]["stop_next"] == 99.4
    assert r["net_R"] is None


def test_e3_with_unverified_rights_censors_75pct_without_fake_breakeven_fill():
    bars = [future(11, hi=111, lo=95, cl=108),
            future(12, hi=121, lo=90, cl=110,
                   unverified_corporate_action=True)]
    r = m.simulate(spec(), history(), bars, e3_be())
    assert r["status"] == "RIGHT_CENSORED"
    assert r["net_R"] is None
    assert r["remaining_fraction"] == .75
    assert r["stop_log"][0]["stop_next"] == 99.4


def test_e3_break_even_requires_two_partial_targets_second_activation_and_tick():
    with pytest.raises(ValueError):
        m.validate_policy(replace(e3_be(), tick_size=None))
    with pytest.raises(ValueError):
        m.validate_policy(replace(e3_be(), sell_first=0))
    with pytest.raises(ValueError):
        m.validate_policy(replace(e3_be(), trail_after="first"))
    with pytest.raises(ValueError):
        m.validate_policy(replace(e3_be(), tick_size=-.1))
