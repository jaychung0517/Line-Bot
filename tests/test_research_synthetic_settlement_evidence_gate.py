from dataclasses import replace
from datetime import date
from decimal import Decimal
import pytest
from research_backtest.synthetic_settlement_evidence_gate import SettlementEvidence, assess

BASE = SettlementEvidence(date(2026, 11, 10), date(2026, 11, 12), "issuer-A", 1000,
                          Decimal("10000"), "TWD", "synthetic-1", "a"*64, "b"*64, True, True)

def test_all_fields_still_not_real_execution():
    result = assess(BASE, asof=date(2026, 11, 13), expected_issuer="issuer-A")
    assert result["status"] == "SYNTHETIC_EVIDENCE_FIELDS_COMPLETE_NOT_AUTHENTICATED"
    assert result["actual_execution_verified"] is False
    assert result["external_quality_gates"] == "NOT_VERIFIED"

@pytest.mark.parametrize("change,reason", [
    ({"settlement_date":None}, "SETTLEMENT_DATE_INVALID"),
    ({"settlement_date":date(2026,11,9)}, "SETTLEMENT_DATE_INVALID"),
    ({"settlement_date":date(2026,11,16)}, "SETTLEMENT_NOT_YET_OBSERVED"),
    ({"issuer_id":"issuer-B"}, "ISSUER_IDENTITY_NOT_VERIFIED"),
    ({"shares":0}, "INVALID_SHARES"),
    ({"shares":True}, "INVALID_SHARES"),
    ({"cash_amount":Decimal("NaN")}, "INVALID_CASH"),
    ({"currency":"USD"}, "CURRENCY_NOT_VERIFIED"),
    ({"execution_id":None}, "EXECUTION_ID_MISSING"),
    ({"broker_confirmation_sha256":"A"*64}, "BROKER_PROOF_MISSING"),
    ({"settlement_confirmation_sha256":None}, "SETTLEMENT_PROOF_MISSING"),
    ({"settlement_calendar_verified":False}, "SETTLEMENT_CALENDAR_NOT_VERIFIED"),
    ({"issuer_pit_verified":False}, "ISSUER_PIT_NOT_VERIFIED"),
    ({"trade_date":date(2026,11,14)}, "TRADE_FUTURE_TO_ASOF"),
])
def test_missing_evidence_fails_closed(change,reason):
    result=assess(replace(BASE,**change),asof=date(2026,11,13),expected_issuer="issuer-A")
    assert result["status"]=="STOP_REVIEW_REQUIRED"
    assert reason in result["reasons"]
    assert not result["actual_execution_verified"]
