from datetime import date, datetime, timedelta, timezone

import pytest

from research_backtest.synthetic_corporate_action_pit import (
    CorporateActionEvidence, known_actions_asof, require_action_safe_window,
)

AT = datetime(2020, 1, 1, tzinfo=timezone.utc)
DAY = date(2020, 1, 10)


def action(**changes):
    fields = dict(security_id="synthetic-issuer-1", ex_date=DAY,
                  action_type="SPLIT", announced_at=AT,
                  source_id="synthetic-exchange", factor=2.0)
    fields.update(changes)
    return CorporateActionEvidence(**fields)


def test_known_announcement_visible_at_decision_only():
    late = action(announced_at=AT + timedelta(days=1))
    assert known_actions_asof([late], "synthetic-issuer-1", AT) == ()
    assert known_actions_asof([late], "synthetic-issuer-1",
                             AT + timedelta(days=1)) == (late,)


def test_wrong_issuer_does_not_leak():
    assert known_actions_asof([action()], "synthetic-issuer-2", AT) == ()


def test_conflicting_duplicate_action_evidence_rejected():
    with pytest.raises(ValueError, match="ambiguous"):
        known_actions_asof([action(), action(source_id="second")],
                           "synthetic-issuer-1", AT)


def test_unverified_coverage_fails_even_with_no_actions():
    with pytest.raises(ValueError, match="NOT_VERIFIED"):
        require_action_safe_window([], "synthetic-issuer-1",
                                   DAY, DAY, AT)


def test_action_in_window_blocks_naive_raw_returns():
    with pytest.raises(ValueError, match="audited"):
        require_action_safe_window([action()], "synthetic-issuer-1",
                                   DAY, DAY, AT, coverage_verified=True)


def test_action_outside_window_and_verified_coverage():
    assert require_action_safe_window([action()], "synthetic-issuer-1",
                                      DAY + timedelta(days=1),
                                      DAY + timedelta(days=2),
                                      AT, coverage_verified=True)


def test_invalid_factor_and_naive_timestamp_rejected():
    for factor in (0, -1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            action(factor=factor)
    with pytest.raises(ValueError):
        action(announced_at=AT.replace(tzinfo=None))
    with pytest.raises(ValueError):
        known_actions_asof([], "synthetic-issuer-1",
                           AT.replace(tzinfo=None))


def test_inverted_window_rejected():
    with pytest.raises(ValueError):
        require_action_safe_window([], "synthetic-issuer-1",
                                   DAY, DAY - timedelta(days=1), AT,
                                   coverage_verified=True)


def test_later_announced_action_still_blocks_ex_post_raw_returns():
    # The announcement is invisible at decision time, but its ex-date
    # invalidates an unadjusted return calculated after the holding window.
    late = action(announced_at=AT + timedelta(days=5))
    assert known_actions_asof([late], "synthetic-issuer-1", AT) == ()
    with pytest.raises(ValueError, match="audited"):
        require_action_safe_window([late], "synthetic-issuer-1",
                                   DAY, DAY, AT, coverage_verified=True)
