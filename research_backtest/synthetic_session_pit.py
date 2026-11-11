"""Synthetic-only exchange session and suspension PIT guard.

A missing quote is NOT a suspension, zero volume is NOT proof of suspension,
and a retrospective exchange calendar must not be treated as a pre-trade
announcement. No live data source is accessed.
"""
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class SessionEvidence:
    market: str
    session_day: date
    status: str
    published_at: datetime
    source_id: str

    def __post_init__(self):
        if self.market not in {"TWSE", "TPEX"}:
            raise ValueError("unsupported market")
        if self.status not in {"OPEN", "CLOSED"}:
            raise ValueError("unknown session status")
        if not self.source_id or self.published_at.tzinfo is None:
            raise ValueError("source and timezone-aware publication required")


@dataclass(frozen=True)
class SecurityHaltEvidence:
    security_id: str
    market: str
    session_day: date
    halted: bool
    published_at: datetime
    source_id: str

    def __post_init__(self):
        if not self.security_id or self.market not in {"TWSE", "TPEX"}:
            raise ValueError("invalid security/market")
        if type(self.halted) is not bool:
            raise ValueError("halt must be explicitly boolean")
        if not self.source_id or self.published_at.tzinfo is None:
            raise ValueError("source and timezone-aware publication required")


def _visible(records, decision_at):
    if decision_at.tzinfo is None:
        raise ValueError("timezone-aware decision required")
    return [r for r in records if r.published_at <= decision_at]


def require_tradable_asof(sessions, halts, security_id, market, day, decision_at):
    """Fail closed on missing, contradictory, or late-published evidence.

    Explicit OPEN and explicitly not halted are required, independently.
    This is a synthetic decision-time test, not a real trading calendar.
    """
    s = _visible((r for r in sessions if r.market == market and
                  r.session_day == day), decision_at)
    h = _visible((r for r in halts if r.security_id == security_id and
                  r.market == market and r.session_day == day), decision_at)
    if len(s) != 1 or s[0].status != "OPEN":
        raise ValueError("session not confirmed open as of decision")
    if len(h) != 1 or h[0].halted:
        raise ValueError("security tradability not confirmed as of decision")
    return True


def require_observed_bar(bar_present, volume):
    """No synthetic bar creation from a missing day; zero is not a halt."""
    if type(bar_present) is not bool or not bar_present:
        raise ValueError("missing price bar")
    if isinstance(volume, bool) or not isinstance(volume, (int, float)):
        raise ValueError("invalid volume")
    from math import isfinite
    if not isfinite(volume) or volume < 0:
        raise ValueError("invalid volume")
    return True
