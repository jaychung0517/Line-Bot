"""Fail-closed synthetic point-in-time corporate-action evidence gate.

No network, production dependency, trading order or actual company-event claim.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Mapping

EVENT_TYPES = frozenset({"split", "reverse_split", "cash_dividend", "stock_dividend", "rights", "capital_reduction", "symbol_change", "delisting"})
REQUIRED = ("issuer_id", "market", "event_type", "ex_date", "published_at", "observed_at", "source_sha256", "source_license")
VALID_MARKETS = frozenset({"TWSE", "TPEX"})


def _utc(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO8601 string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timezone required")
    return parsed.astimezone(timezone.utc)


def _date(value: object) -> date:
    if not isinstance(value, str):
        raise ValueError("date must be string")
    return date.fromisoformat(value)


def evaluate_event(event: Mapping[str, object], decision_at: str, *,
                   expected_issuer_id: str, expected_market: str,
                   complete_event_coverage: bool = False) -> dict[str, object]:
    """Return evidence classification, never a trading authorization.

    Both event publication and ingestion must precede decision time. Missing
    evidence cannot be interpreted as 'no event'; caller must independently
    establish completeness of the issuer/day event source.
    """
    failures: list[str] = []
    for key in REQUIRED:
        if not isinstance(event.get(key), str) or not str(event[key]).strip():
            failures.append("missing_" + key)
    if failures:
        return {"status": "NOT_VERIFIED", "reasons": failures, "trade_authorized": False}
    if event["issuer_id"] != expected_issuer_id or event["market"] != expected_market or event["market"] not in VALID_MARKETS:
        failures.append("issuer_market_mismatch")
    if event["event_type"] not in EVENT_TYPES:
        failures.append("unknown_event_type")
    sha = str(event["source_sha256"])
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        failures.append("invalid_source_sha256")
    if str(event["source_license"]).lower() in {"unknown", "unverified", "restricted", "none"}:
        failures.append("license_not_verified")
    try:
        decision = _utc(decision_at)
        published = _utc(event["published_at"])
        observed = _utc(event["observed_at"])
        _date(event["ex_date"])
        if published > decision or observed > decision:
            failures.append("not_known_asof")
        if observed < published:
            failures.append("observed_before_published")
    except (ValueError, TypeError, OverflowError):
        failures.append("invalid_date_or_timestamp")
    if event["event_type"] in {"split", "reverse_split", "stock_dividend", "rights", "capital_reduction"}:
        try:
            factor = Decimal(str(event.get("adjustment_factor", "")))
            if not factor.is_finite() or factor <= 0:
                raise ValueError("factor must be positive")
        except (InvalidOperation, ValueError):
            failures.append("missing_or_invalid_adjustment_factor")
    if not complete_event_coverage:
        failures.append("incomplete_event_coverage")
    return {"status": "NOT_VERIFIED" if failures else "EVIDENCE_ELIGIBLE_FOR_REVIEW",
            "reasons": failures, "trade_authorized": False}
