"""Pure synthetic tests: no internet, account, trades, or source data writes.

The on-main separate research workflow checks real immutable official archives
from 6149 and 8053; this unit suite enforces date/as-of/quote/fill semantics.
"""
import pytest
from research_backtest import historic_issuer_day_execution_evidence_machine as m


def case(market=m.UNKNOWN_MARKET,status=m.UNKNOWN_STATUS,quote=m.PRICE,**kwargs):
    return m.gate(market_session=market,special_status=status,quote_state=quote,**kwargs)


def test_market_closed_and_explicit_stopped_are_absolute_no_fill():
    assert case(market=m.CLOSED_MARKET,status=m.NORMAL)== "DENY_CONFIRMED_EXCHANGE_CLOSED"
    assert case(status=m.STOPPED,quote=m.UNPRICED)== "DENY_CONFIRMED_STOCK_STOPPED"
    assert case(market=m.OPEN_MARKET,status=m.STOPPED,quote=m.PRICE)== "DENY_CONFIRMED_STOCK_STOPPED"


def test_absence_of_stock_from_exception_status_table_is_never_normal():
    assert case(market=m.OPEN_MARKET,status=m.UNKNOWN_STATUS,quote=m.PRICE,
                ordinary_share_pit_verified=True,status_published_before_order=True,
                order_price_limit_settlement_verified=True)==(
                    "REVIEW_SPECIAL_STATUS_ABSENCE_IS_NOT_NORMAL"
                )
    assert "NORMAL" not in m.UNKNOWN_STATUS


def test_positive_reported_thousand_shares_without_price_does_not_fill():
    assert case(status=m.PERIODIC,quote=m.UNPRICED)==(
        "REVIEW_NO_QUOTED_EXECUTION_PRICE_PERIODIC")
    assert case(status=m.UNKNOWN_STATUS,quote=m.NO_QUOTE)==(
        "REVIEW_NO_QUOTED_EXECUTION_PRICE")
    assert case(status=m.NORMAL,quote=m.UNPRICED,market=m.OPEN_MARKET,
                ordinary_share_pit_verified=True,status_published_before_order=True,
                order_price_limit_settlement_verified=True)==(
                    "REVIEW_NO_QUOTED_EXECUTION_PRICE")


def test_periodic_and_altered_require_separate_trade_microstructure():
    assert case(status=m.PERIODIC,quote=m.PRICE)==(
        "REVIEW_PERIODIC_AUCTION_AND_QUEUE")
    assert case(status=m.ALTERED,quote=m.PRICE)==(
        "REVIEW_ALTERED_TRADE_REQUIREMENTS")


def test_issuer_point_in_time_and_historic_market_calendar_must_be_proven():
    assert case(status=m.NORMAL,quote=m.PRICE)==(
        "REVIEW_EXCHANGE_SESSION_UNVERIFIED")
    assert case(market=m.OPEN_MARKET,status=m.NORMAL)==(
        "REVIEW_ISSUER_CLASS_AND_VENUE_PIT_UNVERIFIED")
    assert case(market=m.OPEN_MARKET,status=m.NORMAL,
                ordinary_share_pit_verified=True)==(
        "REVIEW_STATUS_PUBLICATION_TIME_UNVERIFIED")
    assert case(market=m.OPEN_MARKET,status=m.NORMAL,
                ordinary_share_pit_verified=True,status_published_before_order=True)==(
        "REVIEW_ORDER_PRICE_LIMIT_SETTLEMENT_UNVERIFIED")


def test_even_full_synthetic_attestations_are_only_sim_candidates():
    assert case(market=m.OPEN_MARKET,status=m.NORMAL,quote=m.PRICE,
                ordinary_share_pit_verified=True,status_published_before_order=True,
                order_price_limit_settlement_verified=True)==(
                    "CANDIDATE_ONLY_FOR_ORDER_BOOK_SIM_NOT_A_REAL_FILL")


def test_publication_asof_is_timestamped_timezone_aware_not_source_date():
    assert not m.timestamp_verified_asof(None,"2008-04-25T13:30:00+08:00")
    assert not m.timestamp_verified_asof("2008-04-25T13:40:00+08:00",
                                       "2008-04-25T13:30:00+08:00")
    assert m.timestamp_verified_asof("2008-04-25T13:29:00+08:00",
                                    "2008-04-25T13:30:00+08:00")
    assert m.timestamp_verified_asof("2008-04-25T05:29:00+00:00",
                                    "2008-04-25T13:30:00+08:00")
    assert not m.timestamp_verified_asof("2008-04-25T13:29:00",
                                        "2008-04-25T13:30:00+08:00")


def test_next_day_status_never_T_close_feature_even_if_quote_published():
    assert not m.feature_known_at_signal(
        dated_stock_day="2008-04-28",signal_T_day="2008-04-25",
        publication_timestamp="2008-04-25T13:25:00+08:00",
        T_cutoff="2008-04-25T13:30:00+08:00")
    assert not m.feature_known_at_signal(
        dated_stock_day="2008-04-25",signal_T_day="2008-04-25",
        publication_timestamp=None,T_cutoff="2008-04-25T13:30:00+08:00")
    assert m.feature_known_at_signal(
        dated_stock_day="2008-04-25",signal_T_day="2008-04-25",
        publication_timestamp="2008-04-25T13:25:00+08:00",
        T_cutoff="2008-04-25T13:30:00+08:00")
    assert not m.feature_known_at_signal(
        dated_stock_day="invalid",signal_T_day="2008-04-25",
        publication_timestamp=None,T_cutoff="2008-04-25T13:30:00+08:00")


def test_no_fabricated_or_unsupported_source_state_ever_defaults_to_pass():
    for bad in ("UNPRICED_BUT_CONSIDERED_FILLED", "", None):
        with pytest.raises(ValueError,match="Unsupported"):
            case(status=bad)
    with pytest.raises(ValueError,match="Unsupported"):
        case(quote="MISSING_IN_NORMALIZED_K")
    with pytest.raises(ValueError,match="Unsupported"):
        case(market="ANY_WEEKDAY_ASSUMED_OPEN")


def test_exact_18_real_source_archive_members_must_be_sha_verified():
    with pytest.raises(ValueError,match="SHA"):
        m.archive_rows(b"bad",b"bad",b"bad",b"bad")
    assert len(m.COLUMNS)>=15
    assert m.SCHEMA=="ISSUER_DAY_ASOF_NO_FILL_IMPUTATION_V1"
    assert "DENY_CONFIRMED_STOCK_STOPPED" in m.GATES
    assert "CANDIDATE_ONLY_FOR_ORDER_BOOK_SIM_NOT_A_REAL_FILL" in m.GATES
