"""Synthetic source-code to current-only company-registration tests."""
import csv,io,pytest
from research_backtest.current_transfer_registration_leads import make_rows,csv_bytes,KEYS,PRIOR_HASH,TW_RAW,OTC_RAW

def sample():
    rows=[]
    for i in range(241):
        rows.append({"code":str(5000+i),"comparison":"NO_APPLICATION_MATCH_UNKNOWN",
          "tpex_application_event_count":"0","twse_reported_date":"",
          "verified_issuer_identity":"False","verified_transfer_date":"False",
          "verified_pit_membership":"False"})
    rows[0].update(comparison="DATES_CONSISTENT_TPEX_BEFORE_TWSE",tpex_application_event_count="2",twse_reported_date="2014-01-03")
    rows[1].update(comparison="TWSE_START_UNKNOWN",tpex_application_event_count="1")
    rows[2].update(comparison="DATES_CONSISTENT_TPEX_BEFORE_TWSE",tpex_application_event_count="1")
    twse={
      "5000":{"company_name":"Now A","company_registration_id":"12345678","listed_date_observed":"2014-01-03"},
      "5001":{"company_name":"Now B","company_registration_id":"00000001","listed_date_observed":"2016-01-03"},
      "5004":{"company_name":"Now C","company_registration_id":"11223344","listed_date_observed":"2019-01-03"}}
    return rows,twse,{}

def test_current_id_cannot_be_historic_tpex_proof():
    leads,stats=make_rows(*sample())
    assert len(leads)==3
    assert stats["all_prior_transfer_note_codes"]==241
    assert stats["cross_source_matched_application_codes"]==3
    assert stats["matched_current_twse_count"]==2
    assert stats["matched_current_twse_usable_registration_ids"]==2
    assert stats["matched_not_in_current_twse"]==["5002"]
    assert stats["matched_current_tpex_count"]==0
    assert stats["date_order_compatible_with_current_twse_id"]==1
    assert stats["all_transfer_notes_current_twse_count"]==3
    assert stats["confirmed_historical_transfers"]==0
    assert leads[0]["current_twse_registration_id"]=="12345678"
    assert all(r["same_historical_issuer_verified"] is False for r in leads)
    assert all(r["historical_tpex_registration_id_verified"] is False for r in leads)
    assert len(list(csv.DictReader(io.StringIO(csv_bytes(leads).decode()))))==3

@pytest.mark.parametrize("field",["verified_issuer_identity","verified_transfer_date","verified_pit_membership"])
def test_promoted_historical_flags_rejected(field):
    rows,tw,otc=sample()
    rows[0][field]="True"
    with pytest.raises(ValueError,match="illegally promoted"):
        make_rows(rows,tw,otc)

def test_duplicate_codes_not_silently_collapsed():
    rows,tw,otc=sample()
    rows[1]["code"]="5000"
    with pytest.raises(ValueError,match="distinct"):
        make_rows(rows,tw,otc)

def test_pinned_origins_and_locks():
    assert len(PRIOR_HASH)==len(TW_RAW)==len(OTC_RAW)==64
    assert "full_market_backtest_enabled" in KEYS
    assert "same_historical_issuer_verified" in KEYS
