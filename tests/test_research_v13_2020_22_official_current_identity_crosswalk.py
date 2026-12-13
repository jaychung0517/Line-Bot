"""Synthetic-only tests: immutable 247-code census joined to official CURRENT snapshot hints."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_backtest import v13_2020_22_official_current_identity_crosswalk as m
from research_backtest.v13_2020_22_empty_source_pit_triage import REVIEW_BOTH, REVIEW_LATER


def review(code, *, later=""):
    return {
        "code": code,
        "2020_2022_source_response_state": "SOURCE_REVIEW_REQUIRED",
        "2020_2022_source_rows": 0,
        "2023_2026_source_response_state": (
            "ORIGINAL_SOURCE_REPLAYED" if later else "SOURCE_REVIEW_REQUIRED"
        ),
        "2023_2026_first_price_date_candidate": later,
        "2023_2026_price_bars_candidate": 10 if later else 0,
        "triage": REVIEW_LATER if later else REVIEW_BOTH,
        "official_listing_date_verified": False,
        "historic_ordinary_share_PIT_verified": False,
        "corporate_rights_verified": False,
        "repeat_existing_2020_2022_GET_required": False,
    }


def issuer(code, market, listed, *, reg="12345678"):
    return {
        "market": market, "code": code, "company_name": "Synthetic issuer",
        "company_registration_id": reg, "listed_date_observed": listed,
        "snapshot_only": "True", "point_in_time_verified": "False",
    }


def inputs():
    reviews = [
        review("1234", later="2023-04-02"),
        review("2345", later="2024-03-01"),
        review("3456"), review("4567"),
    ]
    twse = {
        "1234": issuer("1234", "TWSE", "2024-01-01"),
        "3456": issuer("3456", "TWSE", "2017-03-03"),
    }
    tpex = {
        "2345": issuer("2345", "TPEX", "2023-02-02"),
    }
    expected = {"zero_source": 4, "recent_price": 2, "both_empty": 2}
    return reviews, twse, tpex, expected


def test_all_classes_remain_leads_not_backtest_eligibility():
    reviews, twse, tpex, expected = inputs()
    report, rows = m.reconcile(reviews, twse, tpex, expected_counts=expected)
    assert [x["current_snapshot_review_class"] for x in rows] == [
        "LATER_PRICE_PREDATES_CURRENT_MARKET_LISTING_REVIEW",
        "POST_2022_CURRENT_MARKET_LISTING_DATE_LEAD_ONLY",
        "BY_2022_CURRENT_MARKET_LISTING_DATE_LEAD_PRICE_GAP_REVIEW",
        "ABSENT_FROM_CURRENT_SNAPSHOTS_NEEDS_HISTORIC_DELIST_TRANSFER_SOURCE",
    ]
    assert report["source_review_codes"] == 4
    assert report["recent_price_codes"] == 2
    assert report["both_empty_codes"] == 2
    assert report["quality_gate"] == "STOP_REVIEW_REQUIRED"
    assert not report["official_historic_2020_22_issuer_day_verified"]
    assert all(row["historical_listing_interval_verified"] is False for row in rows)
    assert all(row["historical_ordinary_share_pit_verified"] is False for row in rows)
    assert all(row["requires_official_2020_22_roster"] is True for row in rows)


def test_same_code_two_current_markets_is_never_silently_resolved():
    reviews, twse, tpex, expected = inputs()
    tpex["3456"] = issuer("3456", "TPEX", "2010-01-01", reg="88776655")
    report, rows = m.reconcile(reviews, twse, tpex, expected_counts=expected)
    assert rows[2]["current_snapshot_review_class"] == (
        "TWO_CURRENT_MARKETS_SAME_CODE_NEEDS_ISSUER_IDENTITY_REVIEW"
    )
    assert rows[2]["requires_issuer_lifecycle_review"]
    assert not report["delisted_and_transferred_issuer_coverage_verified"]


@pytest.mark.parametrize("problem", [
    "duplicate", "faked_pit", "row_count", "missing_date", "invalid_date", "phantom_price",
])
def test_fail_closed_on_changed_roster_or_source_state(problem):
    reviews, twse, tpex, expected = inputs()
    if problem == "duplicate":
        reviews[1]["code"] = "1234"
    elif problem == "faked_pit":
        reviews[0]["official_listing_date_verified"] = True
    elif problem == "row_count":
        reviews[0]["2020_2022_source_rows"] = 1
    elif problem == "missing_date":
        reviews[0]["2023_2026_first_price_date_candidate"] = ""
    elif problem == "invalid_date":
        twse["1234"]["listed_date_observed"] = "2024/01/01"
    elif problem == "phantom_price":
        reviews[2]["2023_2026_first_price_date_candidate"] = "2025-01-01"
    with pytest.raises(ValueError):
        m.reconcile(reviews, twse, tpex, expected_counts=expected)


def test_rejects_placeholder_identity_and_current_pit_assertion():
    reviews, twse, tpex, expected = inputs()
    twse["1234"]["company_registration_id"] = "00000000"
    with pytest.raises(ValueError, match="Invalid current official"):
        m.reconcile(reviews, twse, tpex, expected_counts=expected)
    twse["1234"]["company_registration_id"] = ""
    twse["1234"]["point_in_time_verified"] = "True"
    with pytest.raises(ValueError, match="mislabeled as PIT"):
        m.reconcile(reviews, twse, tpex, expected_counts=expected)


def test_run_reuses_source_integrity_gates_without_any_api(monkeypatch, tmp_path):
    reviews, twse, tpex, _ = inputs()
    # Only this test's four-code synthetic fixture may bypass the production
    # immutable 247/143/104 check; production CLI has no override flag.
    original_reconcile = m.reconcile

    def synthetic_reconcile(items, a, b):
        return original_reconcile(
            items, a, b,
            expected_counts={"zero_source": 4, "recent_price": 2, "both_empty": 2},
        )

    monkeypatch.setattr(m, "reconcile", synthetic_reconcile)
    monkeypatch.setattr(m, "triage", lambda *_: ({
        "2020_2022_state_json_sha256": "a" * 64,
        "2023_2026_state_json_sha256": "b" * 64,
        "2020_2022_zero_source_row_codes": 4,
    }, reviews))
    def load(_, market):
        records = twse if market == "TWSE" else tpex
        return records, {"raw_sha256": ("a" if market == "TWSE" else "b") * 64}
    monkeypatch.setattr(m, "load_snapshot", load)
    out = tmp_path / "private_qa"
    report = m.run(Path("not_touched1"), Path("not_touched2"),
                   Path("not_touched3"), Path("not_touched4"), out)
    assert report["private_csv_sha256"]
    assert report["private_csv_bytes"] > 0
    assert report["quality_gate"] == "STOP_REVIEW_REQUIRED"
    assert (out / "official_current_identity_review_summary.json").is_file()
    assert "1234" in (out / "2020_22_247_current_official_identity_review_PRIVATE.csv").read_text(
        encoding="utf-8-sig"
    )
    with pytest.raises(FileExistsError):
        m.run(Path("x"), Path("y"), Path("z"), Path("w"), out)
    assert json.loads((out / "official_current_identity_review_summary.json").read_text())[
        "official_historic_2020_22_issuer_day_verified"
    ] is False
