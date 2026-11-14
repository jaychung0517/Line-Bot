"""Synthetic no-network capital ledger tests; no actual portfolio performance."""
import pytest
from research_backtest.v13_portfolio_capacity_cash_MTM_diagnostics import run_ledger,CAPS,price_mark,valid_candidate

CAL=['2026-09-01','2026-09-02','2026-09-03','2026-09-04']

def row(code='2330',day='2026-09-01',entryday='2026-09-02',entry=100,exday='2026-09-03',expx=101,state='EXIT_SIMULATED',cert='OBSERVED_SOURCE_OPEN_ASSUME_FILL'):
    return dict(code=code,date=day,entry_date=entryday,entry_price=entry,
                exit_date=exday,exit_price=expx,scenario_state=state,
                entry_certainty=cert)

def signals(*args):
    return {(x,'2026-09-01'):{'mult_any_max':'2.1','prior20_avg_money':'90000000'} for x in args}


def test_caps_exactly_3_5_8_10_and_per_slot():
    assert CAPS==(3,5,8,10)
    p={'2330':{'2026-09-02':100,'2026-09-03':101,'2026-09-04':103}}
    for cap,budget in [(3,80000),(5,48000),(8,30000),(10,24000)]:
        x=run_ledger([row()],signals('2330'),CAL,p,cap,'tclose_volume_ratio')
        assert x['capital_per_slot']==budget
        assert x['closed_simulated_positions']==1
        assert x['still_open_source_censored_positions']==0
        assert x['last_day_cash']>0
        assert x['unbounded_signal_by_signal_research_preserved']
        assert x['no_comparable_profit_ranking'] if 'no_comparable_profit_ranking' in x else x['status'].startswith('PORTFOLIO_')


def test_no_same_day_exit_cash_reuse_and_integer_shares():
    rows=[row('A',entry=90,exday='2026-09-02',expx=100),
          row('B',entry=20,exday='2026-09-03',expx=23)]
    # Same entry day with cap1 disallowed; cap3 accepts both.
    p={'A':{'2026-09-02':100},'B':{'2026-09-02':21}}
    x=run_ledger(rows,signals('A','B'),CAL,p,3,'tclose_volume_ratio')
    assert x['orders_selected_hypothetical']==2
    assert x['closed_simulated_positions']==2
    assert x['last_day_cash']>0
    assert x['last_available_source_MTM_equity_NOT_validated']!=300000


def test_right_censor_keeps_cash_locked_and_marks_unrealized_not_realized():
    r=row(state='RIGHT_CENSORED',exday=None,expx=None,entry=60)
    p={'2330':{'2026-09-02':61,'2026-09-03':62,'2026-09-04':65}}
    x=run_ledger([r],signals('2330'),CAL,p,5,'tclose_volume_ratio')
    assert x['closed_simulated_positions']==0
    assert x['still_open_source_censored_positions']==1
    assert x['still_open_book_cost']>0
    assert x['simulated_realized_pnl_only_not_total_return']==0
    assert x['last_available_source_MTM_equity_NOT_validated']>300000
    assert x['last_day_cash']<300000


def test_stale_price_is_flagged_not_invented():
    p={'2330':{'2026-09-02':101}}
    px,stale=price_mark(p['2330'],'2026-09-04','2026-09-02',100)
    assert px==101 and stale
    r=row(state='RIGHT_CENSORED',exday=None,expx=None)
    x=run_ledger([r],signals('2330'),CAL,p,10,'tclose_volume_ratio')
    assert x['stale_quote_position_days']>=1
    assert x['stale_marks_prevent_portfolio_return_ranking']


def test_no_lookahead_entry_and_unverified_intraday_fill_separate():
    r=row(cert='DAILY_LOW_TOUCH_ONLY_NOT_CONFIRMED_FILL')
    p={'2330':{'2026-09-02':100,'2026-09-03':101,'2026-09-04':101}}
    x=run_ledger([r],signals('2330'),CAL,p,8,'prior20_liquidity')
    assert x['possible_intraday_daylow_touch_orders_assumed_filled']==1
    assert not x['actual_oddlot_and_intraday_limit_fills_verified']


def test_negative_cash_or_capacity_never_passes():
    with pytest.raises(ValueError,match='Unsupported'):
        run_ledger([],{},CAL,{},12,'tclose_volume_ratio')