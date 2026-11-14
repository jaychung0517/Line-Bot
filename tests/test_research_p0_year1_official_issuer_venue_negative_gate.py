"""Pure offline P0 venue-timeline negative-guard tests; no FinMind calls."""
import pytest

from research_backtest import p0_year1_official_issuer_venue_negative_gate as p


def test_official_temporary_venue_change_6423_not_false_total_delist():
    assert p.source_venue_verdict("6423","TWSE","2026-01-22") == (
        "REPORTED_OFFICIAL_VENUE_EXIT_REENTRY_IDENTITY_NEEDS_REVIEW")
    assert p.source_venue_verdict("6423","TPEX","2026-01-21") == (
        "NOT_THAT_VENUE_BEFORE_DATED_OFFICIAL_ENTRY")
    assert p.source_venue_verdict("6423","TPEX","2026-01-22") == (
        "PIT_ORDINARY_ISSUER_DAY_NOT_VERIFIED")
    assert not p.asof_ordinary_eligibility("6423","TPEX","2026-01-22")


def test_pre_twse_listing_finmind_code_days_are_never_twse_stock_days():
    assert p.source_venue_verdict("8908","TWSE","2026-10-15").startswith("NOT_THAT_VENUE")
    assert p.source_venue_verdict("5236","TWSE","2026-07-15").startswith("NOT_THAT_VENUE")
    assert p.source_venue_verdict("6467","TWSE","2026-10-20").startswith("PIT_")
    assert not p.asof_ordinary_eligibility("2330","TWSE","2026-11-13")


def test_tpex_suspension_does_not_equate_to_delist():
    assert p.source_venue_verdict("8183","TPEX","2026-09-23").startswith("OFFICIAL_VENUE_SUSPENSION")
    assert p.source_venue_verdict("8183","TPEX","2026-10-01").startswith("REPORTED_OFFICIAL_VENUE_EXIT")
    assert p.source_venue_verdict("8183","TPEX","2026-09-22").startswith("PIT_")


def test_issuer_identity_cannot_be_inferred_from_old_expost_delisting_code():
    for code in ("2301", "2432"):
        assert p.source_venue_verdict(code,"TWSE","2026-11-13").startswith("PIT_")
    with pytest.raises(ValueError,match="Unsupported"):
        p.source_venue_verdict("6423","EMERGING","2026-01-22")


def test_roc_dates_with_2000s_and_volume_contract_no_hindsight_scaling():
    assert p.official_roc_to_iso("115/01/22")=="2026-01-22"
    assert p.official_roc_to_iso("097/09/01")=="2008-09-01"
    with pytest.raises(ValueError):
        p.official_roc_to_iso("115/13/01")
    assert p.volume_scope_gate(8497000,8514832,8514832).startswith("ONE_DAY_")
    assert p.volume_scope_gate(6695000,6768000,6767005).startswith("SOURCE_SCOPE")
    assert p.volume_scope_gate(6695000,6695000,6767005).startswith("SOURCE_SCOPE")
    assert p.P0_FORMAL_BACKTEST_GATE=="STOP_REVIEW_REQUIRED"
