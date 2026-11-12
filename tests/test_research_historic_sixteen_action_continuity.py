"""Offline synthetic invariants: NO market HTTP, no issuer-census permission."""
import math

import pytest

from research_backtest.historic_sixteen_action_continuity import (
    CASES, STATE, GAP_ABS_SINGLE, GAP_LONG_DAYS, GAP_LONG_ABS,
    economic_scenario, gap_candidate, date_diff, compute, LIMITS,
)


def test_four_historical_case_list_and_pinned_reference_dates():
    assert len(CASES) == 4
    assert {x["code"] for x in CASES} == {"3682","4725","4803","4947"}
    assert len({(x["code"],x["effective"]) for x in CASES}) == 4
    assert all(x["source"].startswith("https://") for x in CASES)
    assert all(x["prior"] < x["effective"] and x["shares"] > 0 for x in CASES)
    assert len(LIMITS) >= 6 and STATE.endswith("ONLY")


@pytest.mark.parametrize("code,pre_close,post_open,new_shares,cash", [
    ("3682",6.95,10.05,.65543142,0.0),
    ("4725",6.62,16.10,.4521275,0.0),
    ("4803",58.9,39.9,1.5,.6),
    ("4947",262.0,214.5,1.2,6.0),
])
def test_dated_corporate_entitlement_cannot_be_naive_same_share_gap(
        code,pre_close,post_open,new_shares,cash):
    action=next(x for x in CASES if x["code"]==code)
    gross,why=economic_scenario(pre_close,post_open,action["prior"],
                                action["effective"],code)
    assert why == action
    assert math.isclose(gross, (post_open * new_shares + cash)/pre_close - 1,
                        abs_tol=1e-12, rel_tol=0)
    assert not math.isclose(gross,post_open/pre_close-1,abs_tol=.0001)


def test_4803_rights_and_dividend_are_accrued_entitlement_not_cash_in_account():
    gross,action=economic_scenario(58.9,39.9,"2020-11-02","2020-11-03","4803")
    assert action["cash"]==.6
    assert math.isclose(gross, 1.5*39.9/58.9 + .6/58.9 - 1, abs_tol=1e-10)
    assert .02 < gross < .04
    assert 39.9/58.9-1 < -.3


def test_4947_same_day_ex_right_cash_does_not_mean_a_market_drop():
    gross,_=economic_scenario(262.,214.5,"2016-08-18","2016-08-19","4947")
    assert 0 < gross < .02
    assert 214.5/262.-1 < -.18


@pytest.mark.parametrize("code,entry,exit,should_cross", [
    ("3682","2020-01-08","2020-01-20",True),
    ("4725","2020-07-08","2020-07-20",True),
    ("4803","2020-11-02","2020-11-03",True),
    ("4947","2016-08-18","2016-08-19",True),
    ("3682","2020-01-20","2020-01-22",False),
    ("4803","2020-11-03","2020-11-04",False),
    ("4947","2016-08-17","2016-08-18",False),
    ("2330","2020-11-02","2020-11-03",False),
])
def test_no_action_for_buying_on_exday_or_wrong_code(code,entry,exit,should_cross):
    gross,act=economic_scenario(10., 12.,entry,exit,code)
    assert (act is not None) is should_cross
    if not should_cross: assert math.isclose(gross,.2,abs_tol=1e-9)


@pytest.mark.parametrize("before,after,prior,new,expected", [
    (100,80,"2020-05-04","2020-05-05","ABS_OPEN_TO_PREV_CLOSE_GE_18PCT"),
    (100,82,"2020-05-04","2020-05-05","ABS_OPEN_TO_PREV_CLOSE_GE_18PCT"),
    (100,92,"2020-05-01","2020-05-11","CALENDAR_GE8_AND_ABS_OPEN_GAP_GE8PCT"),
    (100,99,"2020-05-01","2020-05-11",None),
    (100,89,"2020-05-04","2020-05-05",None),
])
def test_review_screen_is_high_recall_not_action_proof(before,after,prior,new,expected):
    assert gap_candidate(before,after,prior,new) == expected
    assert date_diff(prior,new)>0


def test_invalid_price_and_dates_are_rejected_before_any_rights_adjustment():
    with pytest.raises(ValueError):
        economic_scenario(0., 12., "2020-11-02","2020-11-03","4803")
    with pytest.raises(ValueError):
        economic_scenario(10.,float("nan"),"2020-11-02","2020-11-03","4803")
    with pytest.raises(ValueError):
        economic_scenario(10.,12.,"2020-11-03","2020-11-02","4803")
    with pytest.raises(ValueError):
        gap_candidate(10.,8.,"2020-05-05","2020-05-04")


def test_wrong_original_archives_fail_closed_without_network():
    with pytest.raises(ValueError,match="THREE immutable private"):
        compute(b"fake",b"fake",b"fake")
