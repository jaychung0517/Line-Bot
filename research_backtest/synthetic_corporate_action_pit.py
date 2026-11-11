"""Synthetic-only corporate-action point-in-time safety gates.

This module deliberately has no network, market data or adjustment factors.
It prevents backfilled announcements and ambiguous split/dividend adjustments
from silently entering an event-study return series.
"""
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite


@dataclass(frozen=True)
class CorporateActionEvidence:
    security_id: str
    ex_date: date
    action_type: str
    announced_at: datetime
    source_id: str
    factor: float | None = None

    def __post_init__(self):
        if not self.security_id or not self.source_id:
            raise ValueError("identity and source required")
        if self.action_type not in {"SPLIT", "CASH_DIVIDEND", "STOCK_DIVIDEND", "RIGHTS", "OTHER"}:
            raise ValueError("unsupported corporate action")
        if self.announced_at.tzinfo is None:
            raise ValueError("timezone-aware announcement required")
        if self.factor is not None and (isinstance(self.factor, bool) or
                not isinstance(self.factor, (int, float)) or
                not isfinite(self.factor) or self.factor <= 0):
            raise ValueError("invalid adjustment factor")


def known_actions_asof(actions, security_id, decision_at):
    """Return only known announcements, never retrospectively discovered ones.

    Multiple conflicting records for one security/action/ex-date are rejected
    rather than arbitrarily selecting the last record.
    """
    if decision_at.tzinfo is None or not security_id:
        raise ValueError("valid decision time and security required")
    selected = [a for a in actions if a.security_id == security_id and
                a.announced_at <= decision_at]
    seen = set()
    for a in selected:
        key = (a.security_id, a.ex_date, a.action_type)
        if key in seen:
            raise ValueError("ambiguous corporate action evidence")
        seen.add(key)
    return tuple(sorted(selected, key=lambda a: (a.ex_date, a.action_type)))


def require_action_safe_window(actions, security_id, start_day, end_day,
                               decision_at, coverage_verified=False):
    """Fail closed for trading windows with unverified corporate-action coverage.

    Even a verified no-action assertion needs separate externally validated
    completeness evidence. No inference of 'no actions' from an empty list.
    If an action falls in the window, refuse naive raw-price returns; a
    separately audited total-return engine must handle the adjustment.
    """
    if start_day > end_day:
        raise ValueError("invalid window")
    if coverage_verified is not True:
        raise ValueError("corporate-action coverage NOT_VERIFIED")
    # Decision features use PIT-filtered announcements, but ex-post raw-return
    # integrity must consider *all* actual actions in the holding window.
    # A later-announced split is not a permissible decision feature, yet it
    # still invalidates naive unadjusted price returns.
    known_actions_asof(actions, security_id, decision_at)
    if any(a.security_id == security_id and start_day <= a.ex_date <= end_day
           for a in actions):
        raise ValueError("corporate action requires audited return treatment")
    return True
