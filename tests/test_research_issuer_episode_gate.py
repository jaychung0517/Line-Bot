from datetime import date
from dataclasses import replace

from research_backtest.issuer_episode_gate import Episode, Investor, eligible_at


def valid_episode():
    return Episode("2432", "22089345", "TWSE", date(2023, 5, 31), None,
                   date(2023, 5, 30), True, True, True, True, True, "INNOVATION")


def test_pre_2025_requires_qualified_investor():
    e = valid_episode()
    assert "QUALIFIED_INVESTOR_NOT_VERIFIED" in eligible_at(e, date(2024, 6, 1), Investor())[1]
    assert "RISK_NOTICE_NOT_VERIFIED" in eligible_at(e, date(2024, 6, 1), Investor(innovation_qualified=True))[1]
    assert eligible_at(e, date(2024, 6, 1), Investor(innovation_qualified=True,
               risk_notice_signed_at=date(2024, 5, 31)))[0]


def test_post_2025_requires_prior_risk_notice():
    e = valid_episode()
    d = date(2025, 1, 6)
    assert "RISK_NOTICE_NOT_VERIFIED" in eligible_at(e, d, Investor())[1]
    assert "RISK_NOTICE_NOT_VERIFIED" in eligible_at(e, d, Investor(risk_notice_signed_at=date(2025, 1, 7)))[1]
    assert eligible_at(e, d, Investor(risk_notice_signed_at=d))[0]


def test_2008_exit_cannot_extend_into_2023_reentry():
    e = replace(valid_episode(), start=date(2000, 1, 1), end=date(2008, 9, 1),
                board="MAIN", evidence_known_at=date(2000, 1, 1))
    assert "OUTSIDE_LISTING_EPISODE" in eligible_at(e, date(2023, 5, 31), Investor())[1]


def test_future_name_or_identity_source_cannot_be_backdated():
    e = replace(valid_episode(), code="8497", board="MAIN", start=date(2018, 3, 23),
                evidence_known_at=date(2022, 5, 17))
    assert "PIT_EVIDENCE_NOT_KNOWN" in eligible_at(e, date(2020, 10, 30), Investor())[1]


def test_missing_identity_session_rights_actions_fail_closed():
    e = replace(valid_episode(), issuer_id=None, issuer_identity_verified=False,
                ordinary_share_verified=False, session_verified=False,
                corporate_actions_verified=False, source_rights_verified=False)
    reasons = eligible_at(e, date(2024, 1, 1), Investor())[1]
    for flag in ("ISSUER_ID_NOT_VERIFIED", "SECURITY_TYPE_NOT_VERIFIED",
                 "SESSION_NOT_VERIFIED", "CORPORATE_ACTIONS_NOT_VERIFIED",
                 "SOURCE_RIGHTS_NOT_VERIFIED"):
        assert flag in reasons


def test_unknown_board_fails_closed():
    e = replace(valid_episode(), board="UNKNOWN")
    assert "BOARD_AT_DATE_NOT_VERIFIED" in eligible_at(e, date(2025, 2, 1), Investor())[1]


def test_official_termination_date_first_nonlisted_day_fails():
    e = replace(valid_episode(), board="MAIN",
                end=date(2025, 6, 1))
    assert eligible_at(e, date(2025, 5, 31), Investor())[0]
    assert "OUTSIDE_LISTING_EPISODE" in eligible_at(e, date(2025, 6, 1), Investor())[1]


def test_pre_2025_risk_notice_cannot_be_signed_in_future():
    e = valid_episode()
    errors = eligible_at(e, date(2024, 6, 1),
                         Investor(innovation_qualified=True,
                                  risk_notice_signed_at=date(2024, 6, 2)))[1]
    assert "RISK_NOTICE_NOT_VERIFIED" in errors
