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
