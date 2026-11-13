"""Synthetic tests for OGD31612 actual original SHA-pinned archive replay.

No provider market HTTP or fresh dividend request.
"""
import csv
import io
import json
import pytest

from research_backtest import p0_twse_ogd31612_dividend_decisions as orig
from research_backtest import p0_twse_ogd31612_1278_offline_replay as rec
from tests.test_research_p0_twse_ogd31612_dividend_decisions import fake


def test_official_real_api_board_zero_is_an_unknown_date_not_a_fake_1900_day():
    assert orig.roc_day("0") is None
    assert orig.roc_day("") is None
    assert orig.roc_day("1150311")=="2026-03-11"
    assert orig.roc_day("1151112")=="2026-11-12"


def test_one_original_zero_board_date_retained_without_discarding_issuer_row():
    rows=json.loads(fake())
    rows[8]["董事會（擬議）股利分派日"]="0"
    normalized,summary=orig.normalize(json.dumps(rows,ensure_ascii=False).encode())
    assert len(normalized)==110
    assert summary["source_rows_with_reported_board_proposal_day"]==109
    assert any(x["reported_board_proposal_or_decision_day"]=="" for x in normalized)
    assert all(x["actual_entitlement_and_payment_recorded"] is False for x in normalized)


def test_private_licence_manifest_sha_hard_pinned_no_fake_demo_source():
    assert rec.FROZEN_SOURCE_ZIP_SHA=="460407f9bfebdc3cb9c82819c58320a1d0d4dca5dbc18e67b00b2d96fec66ffd"
    assert rec.FROZEN_ORIGINAL_JSON_SHA=="7c36f16118d5a42cadf8fa9e859a3f6d599a0961e8bc724e021c8ae532af0999"
    with pytest.raises(ValueError,match="SHA"):
        rec.extract_source(b"not-the-actual-owner-private-original-zip")


def test_only_two_original_dividend_fiscal_years_not_20years():
    assert rec.EXPECTED_YEARS=={"2025":1118,"2026":160}
    assert rec.EXPECTED_ROWS==1278
    assert rec.EXPECTED_SOURCE_REPORT_DATE=="2026-11-12"
    assert rec.EXPECTED_CODES==1116
    assert rec.EXPECTED_BOARD==1277
    assert rec.EXPECTED_SHAREHOLDER==551


def test_dividend_cash_decision_rows_not_realized_R_cashflow():
    assert rec.EXPECTED_CASH==927
    assert rec.EXPECTED_STOCK==78
    assert "dividend_decisions_expost" in rec.FILE
    assert "R_" not in orig.COLUMNS
    assert "corporate_action_adjustment_tradeable_R_verified" in orig.COLUMNS


def test_no_unknown_event_field_silently_added_to_derived_csv():
    data=json.loads(fake())
    rows,_=orig.normalize(json.dumps(data,ensure_ascii=False).encode())
    raw=orig.csv_bytes(rows)
    read=list(csv.DictReader(io.StringIO(raw.decode())))
    assert len(read)==110
    assert set(read[0])==set(orig.COLUMNS)
    assert all(x["ordinary_share_PIT_issuer_verified"]=="False" for x in read)
    assert all(x["decision_historically_public_at_reported_board_day_verified"]=="False" for x in read)
