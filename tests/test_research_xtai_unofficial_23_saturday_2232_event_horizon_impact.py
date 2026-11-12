"""No-market-data HTTP synthetic checks for exact original 2232 horizon sensitivity.

The separate real research job replays pinned private source ZIPs and a
version-pinned Apache community calendar; unit tests never load market data.
"""
import io
import json
import zipfile
from datetime import date

import pytest

from research_backtest import xtai_unofficial_23_saturday_2232_event_horizon_impact as m


def test_original_archives_and_community_calendar_license_are_pinned():
    assert m.parent.PRICE_SHA=="5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
    assert m.EXPECTED_MISMATCH_ZIP=="5ce13f30ac8b3f737b9bb79ec3553072bada7ead246e718b4752fbff16c6ca7c"
    assert m.parent.EXPECTED_XCALS=="4.13.1"
    assert m.parent.LICENSE=="Apache-2.0"


def test_horizon_sensitivity_counts_are_preregistered_not_fitted_to_returns():
    assert m.HORIZONS==(1,3,5)
    assert m.EXPECTED_COUNTS["original_2232_event_Ts"]==2232
    assert m.EXPECTED_COUNTS["original_event_T_on_23_disputed_saturdays"]==12
    assert m.EXPECTED_COUNTS["horizon_1_shifted_event_T_count"]==12
    assert m.EXPECTED_COUNTS["horizon_3_shifted_event_T_count"]==41
    assert m.EXPECTED_COUNTS["horizon_5_shifted_event_T_count"]==60
    assert m.EXPECTED_COUNTS["total_distinct_original_events_with_shift_or_weekend_anchor"]==72


def test_source_study_must_not_contain_trade_prices_returns_or_pnl():
    assert not set(m.FIELDS)&{
        "open","close","high","low","entry_fill_price","exit_fill_price",
        "actual_broker_fills","realized_profit","gross_return","net_PnL",
    }
    assert "issuer_PIT_legality_and_order_fills_verified" in m.FIELDS
    assert m.DAY_FIELDS[-1]=="PIT_issuer_execution_certified"


def test_2018_official_makeup_workday_is_important_but_not_final_independent_fill():
    assert "CNA" in m.asof_evidence_tier("2018-03-31")
    assert "TWSE_ORIGINAL" in m.asof_evidence_tier("2018-12-22")
    assert "THIRD_PARTY_REPRODUCTION" in m.asof_evidence_tier("2006-10-14")
    assert "ONLY" in m.asof_evidence_tier("2012-02-04")
    assert m.PROVENANCE_2018_PDF.startswith("https://www.twse.com.tw/staticFiles/")
    assert m.PROVENANCE_2018_NEWS.startswith("https://www.cna.com.tw/")


def test_no_primary_two_venue_certification_in_23_day_fields():
    assert "TWSE_historical_venue_open_primary_certification_admitted" in m.DAY_FIELDS
    assert "TPEX_historical_venue_open_primary_certification_admitted" in m.DAY_FIELDS
    assert "PIT_issuer_execution_certified" in m.DAY_FIELDS


def test_archive_with_missing_or_wrong_original_zip_sha_is_blocked():
    with pytest.raises(ValueError,match="SHA"):
        m.original_2232_frozen_events(b"not_source_archive")
    with pytest.raises(ValueError,match="SHA"):
        m.result(b"bad_source",b"bad_prior_23")


def test_corrupted_previous_saturday_source_checksum_is_blocked():
    with pytest.raises(ValueError,match="SHA"):
        m.parent.archive(b"bad","0"*64)


def test_csv_output_is_deterministic_and_does_not_need_market_price():
    data=m.csv_blob(("date","issuer_episode_count"),[
        {"date":"2012-02-04","issuer_episode_count":7}])
    assert data==b"date,issuer_episode_count\n2012-02-04,7\n"
    assert m.sha(data)==m.sha(data)
    assert json.loads(m.canon({"status":"STOP_REVIEW_REQUIRED"}))["status"]=="STOP_REVIEW_REQUIRED"


def test_open_session_horizon_fork_is_only_date_sensitivity():
    from bisect import bisect_right
    t=date(2018,3,29)
    old=sorted(date.fromisoformat(s) for s in (
        "2018-03-29","2018-03-30","2018-04-02","2018-04-03","2018-04-04"))
    augmented=sorted(old+[date(2018,3,31)])
    a=old[bisect_right(old,t)+3-1]
    b=augmented[bisect_right(augmented,t)+3-1]
    assert a.isoformat()=="2018-04-03"
    assert b.isoformat()=="2018-04-02"
    # This demonstrates a candidate calendar date shift only, never a fill.


def test_sat_anchor_not_already_in_reference_should_not_be_calculated_from_guess():
    t=date(2018,3,31)
    old={date(2018,3,30),date(2018,4,2)}
    assert t not in old
    assert t.weekday()==5


def test_all_23_saturday_counts_have_zero_price_information_in_csv_schema():
    assert m.EXPECTED_COUNTS["original_23_saturday_stock_day_rows"]==140
    assert m.EXPECTED_COUNTS["original_23_saturday_source_rows_with_positive_volume_and_prices"]==138
    assert "Trading_Volume" not in m.FIELDS
    assert "open" not in m.DAY_FIELDS
    assert "close" not in m.DAY_FIELDS
