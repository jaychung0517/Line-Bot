from datetime import date, datetime, timezone

import pytest

from research_backtest.synthetic_identity_intervals import (
    IdentityInterval, require_asof_evidence, resolve_identity, validate_intervals,
)


def row(security, issuer, market, code, start, end=None, kind="stock"):
    return IdentityInterval(security, issuer, market, code, kind,
                            date.fromisoformat(start),
                            date.fromisoformat(end) if end else None)


def test_code_reuse_not_forward_filled():
    old = row("old", "issuer-old", "TPEX", "1234", "2000-01-01", "2005-01-01")
    new = row("new", "issuer-new", "TPEX", "1234", "2010-01-01")
    items = validate_intervals([old, new])
    assert resolve_identity(items, "TPEX", "1234", date(2004, 12, 31)) == old
    assert resolve_identity(items, "TPEX", "1234", date(2010, 1, 1)) == new
    with pytest.raises(ValueError):
        resolve_identity(items, "TPEX", "1234", date(2005, 1, 1))


def test_transfer_requires_nonoverlapping_security_interval():
    before = row("s1", "i1", "TPEX", "2345", "2000-01-01", "2010-01-01")
    after = row("s1", "i1", "TWSE", "2345", "2010-01-01")
    assert len(validate_intervals([before, after])) == 2
    with pytest.raises(ValueError):
        validate_intervals([before, row("s1", "i1", "TWSE", "2345", "2009-12-31")])


def test_ambiguous_market_code_and_identity_mutation_rejected():
    a = row("s1", "i1", "TWSE", "1234", "2000-01-01")
    with pytest.raises(ValueError):
        validate_intervals([a, row("s2", "i2", "TWSE", "1234", "2001-01-01")])
    with pytest.raises(ValueError):
        validate_intervals([a, row("s1", "i2", "TPEX", "9999", "2010-01-01")])


def test_invalid_interval_and_unknown_market():
    with pytest.raises(ValueError):
        row("s1", "i1", "TWSE", "1234", "2000-01-01", "2000-01-01")
    with pytest.raises(ValueError):
        row("s1", "i1", "OTHER", "1234", "2000-01-01")


def test_pit_publication_guard():
    decision = datetime(2020, 1, 2, 9, tzinfo=timezone.utc)
    require_asof_evidence(decision, decision)
    with pytest.raises(ValueError):
        require_asof_evidence(datetime(2020, 1, 3, tzinfo=timezone.utc), decision)
    with pytest.raises(ValueError):
        require_asof_evidence(None, decision)
