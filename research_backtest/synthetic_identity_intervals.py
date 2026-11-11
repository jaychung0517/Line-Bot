"""Synthetic-only historical security identity guards.

No live-data adapter. A code is never a permanent security identifier.
Dates are ISO calendar dates; intervals are [start, end), end=None means open.
"""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class IdentityInterval:
    security_id: str
    issuer_id: str
    market: str
    code: str
    security_type: str
    start: date
    end: date | None = None

    def __post_init__(self):
        if not all((self.security_id, self.issuer_id, self.market,
                    self.code, self.security_type)):
            raise ValueError("missing identity attribute")
        if self.market not in {"TWSE", "TPEX"}:
            raise ValueError("unsupported market")
        if self.end is not None and self.end <= self.start:
            raise ValueError("invalid half-open interval")

    def active(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day < self.end)


def validate_intervals(intervals):
    """Reject overlapping mappings; permit sequential code reuse and transfers.

    A security_id may span non-overlapping market intervals, but must always
    map to the same issuer and security type.
    """
    items = tuple(intervals)
    for i, left in enumerate(items):
        for right in items[i + 1:]:
            overlap = (left.end is None or right.start < left.end) and (
                right.end is None or left.start < right.end)
            if left.security_id == right.security_id:
                if (left.issuer_id, left.security_type) != (
                    right.issuer_id, right.security_type
                ):
                    raise ValueError("security identity mutation")
                if overlap:
                    raise ValueError("overlapping security intervals")
            if (left.market, left.code) == (right.market, right.code) and overlap:
                raise ValueError("overlapping market/code mapping")
    return items


def resolve_identity(intervals, market, code, day):
    """Fail closed: no forward-fill, no retrospective inference."""
    candidates = [item for item in intervals
                  if item.market == market and item.code == code
                  and item.active(day)]
    if len(candidates) != 1:
        raise ValueError("missing or ambiguous point-in-time identity")
    return candidates[0]


def require_asof_evidence(observed_at, decision_at):
    """Publication/observation time must precede or equal decision time."""
    if observed_at is None or observed_at > decision_at:
        raise ValueError("future or unknown evidence at decision time")
