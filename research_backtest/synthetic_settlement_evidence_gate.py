"""Research-only synthetic settlement evidence gate; never infer broker execution.

No real Taiwan settlement calendar, corporate action or brokerage evidence is provided.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

@dataclass(frozen=True)
class SettlementEvidence:
    trade_date: date
    settlement_date: date | None
    issuer_id: str
    shares: int
    cash_amount: Decimal
    currency: str
    execution_id: str | None
    broker_confirmation_sha256: str | None
    settlement_confirmation_sha256: str | None
    settlement_calendar_verified: bool = False
    issuer_pit_verified: bool = False

def _hash_ok(value: str | None) -> bool:
    return bool(value and len(value) == 64 and all(c in "0123456789abcdef" for c in value))

def assess(e: SettlementEvidence, *, asof: date, expected_issuer: str) -> dict:
    """Return fail-closed synthetic QA; never assert that an actual trade occurred."""
    reasons = []
    if not isinstance(e.trade_date, date) or not isinstance(asof, date):
        raise ValueError("invalid dates")
    if e.issuer_id != expected_issuer or not e.issuer_id:
        reasons.append("ISSUER_IDENTITY_NOT_VERIFIED")
    if not isinstance(e.shares, int) or isinstance(e.shares, bool) or e.shares <= 0:
        reasons.append("INVALID_SHARES")
    if not isinstance(e.cash_amount, Decimal) or not e.cash_amount.is_finite() or e.cash_amount <= 0:
        reasons.append("INVALID_CASH")
    if e.currency != "TWD":
        reasons.append("CURRENCY_NOT_VERIFIED")
    if e.trade_date > asof:
        reasons.append("TRADE_FUTURE_TO_ASOF")
    if e.settlement_date is None or not isinstance(e.settlement_date, date) or e.settlement_date < e.trade_date:
        reasons.append("SETTLEMENT_DATE_INVALID")
    elif e.settlement_date > asof:
        reasons.append("SETTLEMENT_NOT_YET_OBSERVED")
    if not e.execution_id:
        reasons.append("EXECUTION_ID_MISSING")
    if not _hash_ok(e.broker_confirmation_sha256):
        reasons.append("BROKER_PROOF_MISSING")
    if not _hash_ok(e.settlement_confirmation_sha256):
        reasons.append("SETTLEMENT_PROOF_MISSING")
    if not e.settlement_calendar_verified:
        reasons.append("SETTLEMENT_CALENDAR_NOT_VERIFIED")
    if not e.issuer_pit_verified:
        reasons.append("ISSUER_PIT_NOT_VERIFIED")
    return {"status": "SYNTHETIC_EVIDENCE_FIELDS_COMPLETE_NOT_AUTHENTICATED" if not reasons else "STOP_REVIEW_REQUIRED",
            "reasons": tuple(reasons), "actual_execution_verified": False,
            "external_quality_gates": "NOT_VERIFIED"}
