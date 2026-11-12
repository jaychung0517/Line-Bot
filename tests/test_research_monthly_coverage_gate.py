"""Synthetic-only tests: historical market census cannot prove PIT universe."""
import pytest
from research_backtest.monthly_coverage_gate import audit_monthly_coverage


def test_missing_denominator_months_are_not_zero():
    r = audit_monthly_coverage(
        [{"month": "2014-07", "twse_count": 800, "tpex_count": 600}],
        [], "2014-07", "2014-09")
    assert len(r["rows"]) == 6
    assert r["rows"][2]["month"] == "2014-08"
    assert r["rows"][2]["status"] == "DENOMINATOR_NOT_OBSERVED"
    assert r["rows"][0]["status"] == "NUMERATOR_NOT_VERIFIED"
    assert r["backtest_enabled"] is False


def test_verified_count_is_only_candidate_ratio():
    r = audit_monthly_coverage(
        [{"month": "2020-12", "twse_count": 100, "tpex_count": 50}],
        [{"month": "2020-12", "market": "twse",
          "distinct_verified_issuer_count": 80}], "2020-12", "2020-12")
    assert r["rows"][0]["candidate_ratio"] == .8
    assert r["rows"][0]["pit_verified"] is False
    assert r["rows"][0]["full_daily_ohlcv_verified"] is False
    assert r["rows"][1]["candidate_ratio"] is None


def test_more_issuers_than_company_denominator_needs_definition_review():
    r = audit_monthly_coverage(
        [{"month": "2020-12", "twse_count": 10, "tpex_count": 0}],
        [{"month": "2020-12", "market": "twse",
          "distinct_verified_issuer_count": 11},
         {"month": "2020-12", "market": "tpex",
          "distinct_verified_issuer_count": 0}], "2020-12", "2020-12")
    assert all(x["status"] == "DEFINITION_MISMATCH_REVIEW" for x in r["rows"])


@pytest.mark.parametrize("den,num", [
    ([{"month": "2020-12", "twse_count": 1, "tpex_count": 1}] * 2, []),
    ([{"month": "2020-12", "twse_count": -1, "tpex_count": 1}], []),
    ([{"month": "2020-12", "twse_count": True, "tpex_count": 1}], []),
    ([], [{"month": "2020-12", "market": "twse",
           "distinct_verified_issuer_count": -1}]),
])
def test_invalid_counts_fail_closed(den, num):
    with pytest.raises(ValueError):
        audit_monthly_coverage(den, num, "2020-12", "2020-12")


def test_missing_2025_tail_not_inferred_from_july():
    r = audit_monthly_coverage(
        [{"month": "2025-07", "twse_count": 1046, "tpex_count": 853}],
        [], "2025-07", "2025-12")
    assert len(r["rows"]) == 12
    assert all(x["status"] == "DENOMINATOR_NOT_OBSERVED" for x in r["rows"][2:])
