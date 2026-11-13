"""Synthetic-only Fugle historical source candidate checks. No HTTP, no secrets."""
import datetime as dt
import json

import pytest

from research_backtest import fugle_historical_source_admission_offline as m


def sample():
    return {
        "symbol": "2330", "type": "EQUITY", "exchange": "TWSE",
        "market": "TSE", "timeframe": "D", "sort": "desc",
        "data": [
            {"date": "2024-01-03", "open": 101.0, "high": 103.0,
             "low": 100.0, "close": 102.0, "volume": 100000, "turnover": 10200000},
            {"date": "2024-01-02", "open": 99.0, "high": 101.0,
             "low": 98.0, "close": 100.0, "volume": 100000, "turnover": 10000000},
        ],
    }


def test_documented_free_source_year_and_max_window_without_holes():
    assert m.EARLIEST_DOCUMENTED_EQUITY_DAY.startswith("2010-")
    chunks = m.plan_windows("2330", m.RESEARCH_START, m.RESEARCH_END)
    assert len(chunks) > 10
    assert chunks[0]["from"] == m.RESEARCH_START
    assert chunks[-1]["to"] == m.RESEARCH_END
    assert all(ch["adjusted"] == "false" and ch["timeframe"] == "D" for ch in chunks)
    assert all((dt.date.fromisoformat(c["to"]) -
                dt.date.fromisoformat(c["from"])).days < 300 for c in chunks)
    for a,b in zip(chunks, chunks[1:]):
        assert (dt.date.fromisoformat(a["to"]) +
                dt.timedelta(days=1)) == dt.date.fromisoformat(b["from"])


def test_no_input_injection_no_unknown_date_ranges():
    for code in ("0050", "91AA", "TWSE", "2330/abc", "2330?x=1", "23300"):
        with pytest.raises(ValueError):
            m.plan_windows(code, "2024-01-01", "2024-12-31")
    for start,end in (
        ("2009-12-31", "2010-01-01"),
        ("2024-12-31","2024-01-01"),
        ("2024-01-01","2027-01-01")
    ):
        with pytest.raises(ValueError):
            m.plan_windows("2330", start, end)


def test_daily_source_shape_validated_without_promoting_to_ordinary_share():
    result = m.validate_synthetic_response(sample(), "2330", "2024-01-01", "2024-01-04")
    assert result["priced_rows"] == 2
    assert result["observed_rows"] == 2
    assert result["invalid_ohlcv"] == 0
    assert result["daily_volume_unit"] == "shares_not_lots"
    assert result["ordinary_share_issuer_PIT"] == "NOT_VERIFIED"
    assert result["venue_holiday_and_halt_calendar"] == "NOT_VERIFIED"
    assert result["broker_actual_fill"] == "NOT_VERIFIED"


def test_reverse_response_order_is_valid_but_duplicate_days_are_not():
    p = sample()
    p["data"] = list(reversed(p["data"]))
    assert m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")["priced_rows"] == 2
    p["data"][1]["date"] = p["data"][0]["date"]
    with pytest.raises(ValueError, match="duplicate"):
        m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")


def test_unknown_or_wrong_market_and_adjusted_source_fail_closed():
    p = sample()
    p["exchange"] = "UNKNOWN"
    with pytest.raises(ValueError, match="exchange"):
        m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")
    p = sample()
    p["adjusted"] = True
    with pytest.raises(ValueError, match="unexpectedly adjusted"):
        m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")
    p = sample()
    with pytest.raises(ValueError, match="explicit adjustment"):
        m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04", adjusted=True)
    p["adjusted"] = True
    assert m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04", adjusted=True)["price_series_adjusted"] is True


def test_zero_volume_positive_price_is_not_a_suspension_or_exchange_holiday():
    p = sample()
    p["data"][0]["volume"] = 0
    r = m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")
    assert r["zero_volume_reported"] == 1
    assert r["venue_holiday_and_halt_calendar"] == "NOT_VERIFIED"


def test_malformed_prices_are_quality_flags_not_retrospective_signal_filter():
    p = sample()
    p["data"][0]["high"] = 90.0
    p["data"][1]["low"] = float("nan")
    r = m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")
    assert r["invalid_ohlcv"] == 2
    assert r["priced_rows"] == 0
    assert r["observed_rows"] == 2
    assert r["ordinary_share_issuer_PIT"] == "NOT_VERIFIED"


def test_404_like_empty_list_is_unknown_not_market_closed():
    p = sample()
    p["data"] = []
    r = m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")
    assert r["source_observation"] == "EMPTY_UNVERIFIED_NOT_PROOF_OF_MARKET_CLOSURE"
    assert r["observed_rows"] == 0
    assert r["venue_holiday_and_halt_calendar"] == "NOT_VERIFIED"


def test_invalid_turnover_bool_and_date_gaps_fail_closed():
    p = sample()
    p["data"][0]["turnover"] = -1
    with pytest.raises(ValueError, match="turnover"):
        m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")
    p = sample()
    p["data"][0]["date"] = "2023-12-31"
    with pytest.raises(ValueError, match="bound"):
        m.validate_synthetic_response(p, "2330", "2024-01-01", "2024-01-04")


def test_no_network_token_or_full_market_claim_in_saved_outputs():
    r = m.offline_review()
    assert r["new_real_provider_HTTP_requests"] == 0
    assert r["free_tier_requires_an_own_valid_API_key"] is True
    assert r["doc_daily_volume_include_odd_lot_block_trade_semantics_reconciled"] is False
    assert r["data_use_bulk_acquisition_and_long_term_private_backup_rights_checked"] is False
    assert set(r["required_gates"].values()) == {"NOT_VERIFIED"}
    o = m.outputs()
    assert len(o) == 2
    assert json.loads(o["quality_gate.json"])["status"] == "STOP_REVIEW_REQUIRED"
    assert m.sha(o["source_feasibility.json"]) == json.loads(o["quality_gate.json"])["review_manifest_sha256"]
    assert o == m.outputs()
