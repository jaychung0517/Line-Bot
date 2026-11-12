"""Offline synthetic unit tests for exchange OPEN sessions vs individual valid K.

Never infer actual exchange calendar from weekdays, actual stock fill from
quote source, or ex ante issuer status from later published source.
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from research_backtest import synthetic_exchange_session_horizon_opportunity as m
from research_backtest.historic_issuer_day_execution_evidence_machine import (
    UNKNOWN_STATUS, PERIODIC, STOPPED, NORMAL, PRICE, UNPRICED, NO_QUOTE,
)

T = date(2024,1,5)
ANN = datetime(2024,1,4,9,0,tzinfo=timezone(timedelta(hours=8)))
CUT = datetime(2024,1,5,13,30,tzinfo=timezone(timedelta(hours=8)))

def sess(day,state="OPEN",published=ANN,verified=True,market="TPEX"):
    return m.VenueSession(market,date.fromisoformat(day),state,published,
                          "HYPOTHETICAL_DO_NOT_USE_AS_REAL_CALENDAR",verified)

def sday(day,state=UNKNOWN_STATUS,quote=PRICE,publication=ANN,market="TPEX",
         verified=False):
    return m.StockDay("FAKE",market,date.fromisoformat(day),state,quote,
                      "FICTIONAL_ISSUER_DAY",publication,
                      ordinary_share_pit_verified=verified,
                      constraints_verified=verified)

def days(*, zero_volume_stock_on_tuesday=False):
    # All eight dates explicitly included. Saturday/Sunday CLOSED are
    # hypotheses, NOT an authentic TWSE/TPEx official historical calendar.
    return (
        sess("2024-01-05"),
        sess("2024-01-06","CLOSED"),
        sess("2024-01-07","CLOSED"),
        sess("2024-01-08"),
        sess("2024-01-09"),
        sess("2024-01-10"),
        sess("2024-01-11"),
        sess("2024-01-12"),
    )

def run(sessions=None,issuer=None):
    return m.opportunity(event_T=T,market="TPEX",stock_id="FAKE",
                         sessions=sessions or days(),
                         securities=issuer or (),event_decision_at=CUT)

def test_original_handwritten_fixture_is_not_real_market_backtest():
    outputs=m.fictional_fixture()
    assert set(outputs)=={
        "fictional_session_aligned_Tplus1_Tplus3_Tplus5.json",
        "manifest.json","quality_gate.json",
    }
    import json
    report=json.loads(outputs["fictional_session_aligned_Tplus1_Tplus3_Tplus5.json"])
    assert report["source_type"]=="SYNTHETIC_HANDWRITTEN_NOT_TWSE_TPEX_FACT"
    assert report["entry_Tplus1"]["day"]=="2024-01-08"
    assert report["exit_Tplus3"]["day"]=="2024-01-10"
    assert report["exit_Tplus5"]["day"]=="2024-01-12"
    assert report["realized_pnl"] is None
    assert report["actual_broker_fills"]==0
    assert json.loads(outputs["quality_gate.json"])["status"]=="STOP_REVIEW_REQUIRED"


def test_exchange_horizon_counts_open_market_sessions_not_valid_stock_bars():
    timeline=m.timeline(event_T=T,market="TPEX",sessions=days(),
                        event_decision_at=CUT)
    assert timeline["status"]=="OFFICIAL_SESSION_EVIDENCE_WINDOW_ONLY"
    assert timeline["source_asof_T_known"] is True
    assert [timeline["targets"][str(h)]["exchange_open_day"] for h in (1,3,5)]==[
        "2024-01-08","2024-01-10","2024-01-12",
    ]
    assert timeline["observed_exchange_open_days_after_T"]==5
    # Jan09 would count as the SECOND venue OPEN session even if no stock
    # execution/quote at all. It cannot be skipped to make T+3 Jan11.


def test_no_quote_on_Tplus2_does_not_remove_official_exchange_session():
    issuer=(
        sday("2024-01-08",NORMAL,PRICE,verified=True),
        sday("2024-01-09",PERIODIC,UNPRICED),
        sday("2024-01-10",STOPPED,NO_QUOTE),
        sday("2024-01-12",NORMAL,PRICE,verified=True),
    )
    out=run(issuer=issuer)
    assert out["exit_Tplus3"]["day"]=="2024-01-10"
    assert out["exit_Tplus3"]["status"]=="DENY_CONFIRMED_STOCK_STOPPED"
    assert out["exit_Tplus3"]["shifted_to_next_valid_stock_K"] is False


def test_stock_halt_on_horizon_exit_is_pending_not_filled_or_rolled():
    out=run(issuer=(sday("2024-01-10",STOPPED,NO_QUOTE),))
    assert out["exit_Tplus3"]["day"]=="2024-01-10"
    assert out["exit_Tplus3"]["unfilled_exit_remains_pending"] is True
    assert out["exit_Tplus3"]["actual_fill"] is False
    assert out["exit_Tplus3"]["quoted_execution_price"] is None
    assert out["realized_pnl"] is None
    assert out["actual_order_records"]==0


def test_Tplus1_periodic_no_price_never_a_filled_entry():
    out=run(issuer=(sday("2024-01-08",PERIODIC,UNPRICED),))
    assert out["entry_Tplus1"]["status"]=="REVIEW_NO_QUOTED_EXECUTION_PRICE_PERIODIC"
    assert out["entry_Tplus1"]["actual_fill"] is False
    assert out["entry_Tplus1"]["quoted_execution_price"] is None


def test_missing_issuer_status_with_real_exchange_date_is_review_not_normal():
    out=run()
    assert out["entry_Tplus1"]["day"]=="2024-01-08"
    assert out["entry_Tplus1"]["status"]=="REVIEW_NO_ISSUER_DAY_SOURCE"
    assert out["actual_broker_fills"]==0


def test_no_row_in_special_status_table_is_not_verified_ordinary_trade():
    out=run(issuer=(sday("2024-01-08",UNKNOWN_STATUS,PRICE),))
    assert out["entry_Tplus1"]["status"]=="REVIEW_SPECIAL_STATUS_ABSENCE_IS_NOT_NORMAL"


def test_even_all_synthetic_issuer_fields_cannot_claim_order_fill_without_cutoff():
    out=run(issuer=(sday("2024-01-08",NORMAL,PRICE,verified=True),))
    # No independently timestamped order decision has been provided, and
    # the source is fictional. It is never marked as a real stock fill.
    assert out["entry_Tplus1"]["status"]=="REVIEW_STATUS_PUBLICATION_TIME_UNVERIFIED"
    assert out["entry_Tplus1"]["actual_fill"] is False


def test_missing_saturday_calendar_does_not_assume_weekend_closed():
    flawed=tuple(x for x in days() if x.day!=date(2024,1,6))
    a=m.timeline(event_T=T,market="TPEX",sessions=flawed,
                 event_decision_at=CUT)
    assert a["status"]==m.MISSING_COVERAGE
    assert a["first_unverified_day"]=="2024-01-06"
    out=run(sessions=flawed)
    assert out["entry_Tplus1"]["status"]==m.MISSING_COVERAGE
    assert out["actual_order_records"]==0


def test_unknown_day_or_unverified_open_never_counted():
    rows=list(days())
    rows[4]=sess("2024-01-09","UNKNOWN")
    a=m.timeline(event_T=T,market="TPEX",sessions=tuple(rows))
    assert a["status"]==m.MISSING_COVERAGE
    rows[4]=sess("2024-01-09","OPEN",verified=False)
    a=m.timeline(event_T=T,market="TPEX",sessions=tuple(rows))
    assert a["status"]==m.MISSING_COVERAGE


def test_complete_but_short_window_explicitly_right_censored():
    out=m.timeline(event_T=T,market="TPEX",sessions=days()[:5],
                   event_decision_at=CUT)
    assert out["targets"]["1"]["exchange_open_day"]=="2024-01-08"
    assert out["targets"]["3"]["status"]==m.CENSORED
    assert out["targets"]["5"]["status"]==m.CENSORED


def test_incomplete_source_asof_T_is_retro_not_exante_feature():
    rows=list(days())
    rows[3]=sess("2024-01-08","OPEN",
                 published=datetime(2024,1,8,14,0,tzinfo=timezone.utc))
    out=m.timeline(event_T=T,market="TPEX",sessions=tuple(rows),
                   event_decision_at=CUT)
    assert out["status"]=="OFFICIAL_SESSION_EVIDENCE_WINDOW_ONLY"
    assert out["targets"]["1"]["exchange_open_day"]=="2024-01-08"
    assert out["source_asof_T_known"] is False


def test_duplicate_date_or_mixed_market_fails_closed():
    with pytest.raises(ValueError,match="duplicate"):
        m.timeline(event_T=T,market="TPEX",sessions=days()+(days()[0],))
    with pytest.raises(ValueError,match="mixed venue"):
        m.timeline(event_T=T,market="TPEX",sessions=days()+(sess("2024-01-13",market="TWSE"),))
    with pytest.raises(ValueError,match="duplicate"):
        run(issuer=(sday("2024-01-08"),sday("2024-01-08")))


def test_unverified_mixed_stock_identity_fails_closed():
    with pytest.raises(ValueError,match="wrong security"):
        m.opportunity(event_T=T,market="TPEX",stock_id="SOME_OTHER",
                      sessions=days(),
                      securities=(sday("2024-01-08"),),event_decision_at=CUT)


def test_invalid_market_session_source_or_naive_datetime_rejected():
    with pytest.raises(ValueError,match="publication"):
        sess("2024-01-08",published=datetime(2024,1,4,9,0))
    with pytest.raises(ValueError,match="unsupported"):
        sess("2024-01-08",state="SUSPENDED")
    with pytest.raises(ValueError,match="market"):
        sess("2024-01-08",market="NASDAQ")
    with pytest.raises(ValueError,match="timezone"):
        m.StockDay("X","TPEX",date(2024,1,8),NORMAL,PRICE,"X",
                   datetime(2024,1,8,9,0))


def test_horizon_count_validation_never_accepts_bool_zero_or_duplicate():
    for h in ((True,3),(0,3),(1,1),[]):
        with pytest.raises(ValueError,match="horizon"):
            m.timeline(event_T=T,market="TPEX",sessions=days(),horizons=h)


def test_no_actual_source_or_broker_fills_claims_on_any_path():
    out=run(issuer=(sday("2024-01-10",STOPPED,NO_QUOTE),))
    assert out["trade_outcome"]==m.NOT_AN_ORDER
    assert out["source_type"]=="SYNTHETIC_HANDWRITTEN_NOT_TWSE_TPEX_FACT"
    for item in ("entry_Tplus1","exit_Tplus3","exit_Tplus5"):
        assert out[item]["actual_fill"] is False
    assert out["realized_pnl"] is None
