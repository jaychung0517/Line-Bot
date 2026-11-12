"""Offline synthetic-only tests of cross-archive historical exit code candidates."""
import pytest
from research_backtest.finmind_twse_historic_exit_crosswalk import (
    is_candidate_code,cross_sources,canonical_csv,FLAGS,START,END
)


def test_preselected_stock_code_pool_excludes_funds_and_depository_receipts():
    for ok in ("1408","3080","4733","2432","8497","9915"):
        assert is_candidate_code(ok)
    for bad in ("0081","00732","00774B","9101","910069","9188",
                "ABC1"," 1234","12345","00632R"):
        assert not is_candidate_code(bad)


def test_date_agree_even_when_retrospective_names_disagree():
    fm=[
        {"stock_id":"3080","date":"2013-02-01","stock_name":"expost_name"},
        {"stock_id":"4733","date":"2016-08-31","stock_name":"renamed"},
        {"stock_id":"0081","date":"2015-12-09","stock_name":"fund"},
        {"stock_id":"9188","date":"2022-03-18","stock_name":"DR"},
    ]
    tw=[
        {"stock_id":"3080","delisted_date":"2013-02-01","company_name":"old_name"},
        {"stock_id":"4733","delisted_date":"2016-08-31","company_name":"old_name"},
        {"stock_id":"2432","delisted_date":"2008-09-01","company_name":"independent"},
    ]
    rows,stat=cross_sources(fm,tw)
    assert stat["finmind_historic_all_code_rows"]==4
    assert stat["finmind_discarded_noncandidate_format_n"]==2
    assert stat["concordant_same_code_same_exit_day_n"]==2
    assert stat["finmind_only_venue_unverified_n"]==0
    assert stat["twse_only_code_review_n"]==1
    assert stat["official_twse_only_codes"]==["2432"]
    assert [r["stock_id"] for r in rows]==["2432","3080","4733"]
    assert len(canonical_csv(rows).splitlines())==4
    assert all(not r["true_issuer_identity_verified"] for r in rows)


def test_finmind_only_is_not_assumed_otc_and_date_conflicts_not_silently_joined():
    fm=[
        {"stock_id":"3080","date":"2013-02-02","stock_name":"expost"},
        {"stock_id":"3202","date":"2025-07-21","stock_name":"expost"},
    ]
    tw=[{"stock_id":"3080","delisted_date":"2013-02-01","company_name":"old"}]
    rows,stat=cross_sources(fm,tw)
    assert stat["source_exit_date_conflict_n"]==1
    assert stat["finmind_only_venue_unverified_n"]==1
    assert rows[0]["code_exit_alignment"]=="BOTH_DATE_CONFLICT_REVIEW"
    assert rows[1]["code_exit_alignment"]=="FINMIND_ONLY_VENUE_UNVERIFIED"
    assert rows[1]["historical_venue_at_exit_verified"] is False


def test_2026_exit_not_excluded_from_2025_risk_set():
    rows,s=cross_sources([{"date":"2026-03-27","stock_id":"3454"}],[])
    assert rows==[]
    assert s["finmind_historic_all_code_rows"]==0
    assert END=="2025-12-31" and START=="2006-01-01"


def test_source_code_reuse_or_multiple_episodes_requires_manual_review():
    fm=[{"date":"2012-01-01","stock_id":"3080"},
        {"date":"2013-02-01","stock_id":"3080"}]
    with pytest.raises(ValueError,match="episode"):
        cross_sources(fm,[])


def test_market_pit_and_historical_company_identity_always_blocked():
    assert "historic_market_venue_verified_for_finmind_only" in FLAGS
    assert "ordinary_share_security_type_verified" in FLAGS
    assert "complete_twse_tpex_issuer_day_census_verified" in FLAGS
    assert "full_market_strategy_pnl_verified" in FLAGS
