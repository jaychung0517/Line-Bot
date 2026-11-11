from datetime import date, datetime, timedelta, timezone

import pytest

from research_backtest.synthetic_session_pit import (
    SessionEvidence, SecurityHaltEvidence, require_observed_bar,
    require_tradable_asof,
)

DAY = date(2020, 1, 2)
AT = datetime(2020, 1, 2, 0, tzinfo=timezone.utc)


def fixtures():
    s = SessionEvidence("TWSE", DAY, "OPEN", AT, "synthetic-calendar")
    h = SecurityHaltEvidence("security-1", "TWSE", DAY, False, AT, "synthetic-halt")
    return s, h


def test_explicit_open_and_not_halted():
    s, h = fixtures()
    assert require_tradable_asof([s], [h], "security-1", "TWSE", DAY, AT)


def test_missing_and_closed_session_fail_closed():
    s, h = fixtures()
    with pytest.raises(ValueError):
        require_tradable_asof([], [h], "security-1", "TWSE", DAY, AT)
    closed = SessionEvidence("TWSE", DAY, "CLOSED", AT, "synthetic-calendar")
    with pytest.raises(ValueError):
        require_tradable_asof([closed], [h], "security-1", "TWSE", DAY, AT)


def test_late_publication_and_retrospective_halt_not_visible():
    s, h = fixtures()
    future = AT + timedelta(days=1)
    late_h = SecurityHaltEvidence("security-1", "TWSE", DAY, False, future, "late")
    with pytest.raises(ValueError):
        require_tradable_asof([s], [late_h], "security-1", "TWSE", DAY, AT)
    late_s = SessionEvidence("TWSE", DAY, "OPEN", future, "late")
    with pytest.raises(ValueError):
        require_tradable_asof([late_s], [h], "security-1", "TWSE", DAY, AT)


def test_halt_and_conflicting_evidence_rejected():
    s, h = fixtures()
    halt = SecurityHaltEvidence("security-1", "TWSE", DAY, True, AT, "halt")
    with pytest.raises(ValueError):
        require_tradable_asof([s], [halt], "security-1", "TWSE", DAY, AT)
    with pytest.raises(ValueError):
        require_tradable_asof([s], [h, halt], "security-1", "TWSE", DAY, AT)


def test_wrong_security_and_market_cannot_cross_fill():
    s, h = fixtures()
    with pytest.raises(ValueError):
        require_tradable_asof([s], [h], "security-2", "TWSE", DAY, AT)
    with pytest.raises(ValueError):
        require_tradable_asof([s], [h], "security-1", "TPEX", DAY, AT)


def test_missing_bar_and_bad_volume_rejected_but_zero_not_halt():
    assert require_observed_bar(True, 0)
    for present, volume in [(False, 0), (True, -1), (True, float("nan")),
                            (True, True), (True, None)]:
        with pytest.raises(ValueError):
            require_observed_bar(present, volume)


def test_unaware_times_and_invalid_status_rejected():
    with pytest.raises(ValueError):
        SessionEvidence("TWSE", DAY, "UNKNOWN", AT, "source")
    with pytest.raises(ValueError):
        SessionEvidence("TWSE", DAY, "OPEN", AT.replace(tzinfo=None), "source")
    with pytest.raises(ValueError):
        require_tradable_asof([], [], "security-1", "TWSE", DAY,
                              AT.replace(tzinfo=None))
