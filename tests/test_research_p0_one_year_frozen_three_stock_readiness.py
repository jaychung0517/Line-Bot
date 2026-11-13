"""Offline tests: year-1 source readiness is not falsely full market or R PnL."""
import csv
from datetime import date,timedelta
import io
import json

import pytest

from research_backtest import p0_one_year_frozen_three_stock_readiness as m
from research_backtest import real_three_stock_event_study as frozen


def synthetic_source(earlier=501):
    histories={}
    for stock in frozen.TICKERS:
        prior=[
            date(2018,1,1)+timedelta(days=i)
            for i in range(earlier)
        ]
        # Need 237 archived valid days first 2025-11-13, last 2026-11-06.
        year_days=[date(2025,11,13)+timedelta(days=i) for i in range(236)]
        year_days.append(date(2026,11,6))
        all_days=prior+year_days
        stream=io.StringIO(newline="")
        writer=csv.DictWriter(stream,fieldnames=(
            "date","stock_id","open","high","low","close",
            "volume_shares","turnover_twd"),lineterminator="\n")
        writer.writeheader()
        writer.writerows([{
            "date":d.isoformat(),"stock_id":stock,
            "open":"25","high":"26","low":"24","close":"25.50",
            "volume_shares":"12345000","turnover_twd":"310000000",
        } for d in all_days])
        histories[f"raw/{stock}.csv"]=stream.getvalue().encode("utf-8")
    events=[
        {"date":"2025-11-13","stock_id":s}
        for s in frozen.TICKERS
    ]
    return histories,events


def test_frozen_real_original_source_and_date_window_are_declared():
    assert m.SRC_ORIGINAL_ZIP_SHA=="4366ec009942d4636a19ee8223c3102983f4773372e4332ec4309bd990ea57cd"
    assert m.SOURCE_ARCHIVE_ARTIFACT_ID==13917481699
    assert m.START=="2025-11-13"
    assert m.REQUESTED_END=="2026-11-13"
    assert m.SOURCE_MAX=="2026-11-06"
    assert m.SCHEMA.endswith("_V1")


def test_synthetic_three_issuer_source_days_and_night_rule_no_full_market():
    parts,events=synthetic_source()
    coverage,day=m.stock_coverage(parts,events)
    assert len(coverage)==3
    assert all(x["valid_observed_OHLCV_days_in_requested_year"]==237
               for x in coverage)
    assert all(x["historical_prior_500_bars_on_event_dates"] is True
               for x in coverage)
    assert all(x["cash_stock_rights_entitlement_ledger_complete"] is False
               for x in coverage)
    assert all(x["independent_official_session_calendar_verified"] is False
               for x in coverage)
    assert all(len(day[s])==738 for s in frozen.TICKERS)


def test_cannot_invent_500_prior_source_bars_for_recently_listed():
    parts,events=synthetic_source(earlier=499)
    with pytest.raises(ValueError,match="500 valid source bars"):
        m.stock_coverage(parts,events)


def test_just_one_event_source_is_allowed_no_500_event_MINIMUM():
    parts,events=synthetic_source()
    coverage,day=m.stock_coverage(parts,events[:1])
    assert sum(x["distinct_valid_volume_signal_events"] for x in coverage)==1
    assert m.EXPECTED_EVENT_TOTAL==38  # pinned cohort, not strategy threshold
    assert day["2330"]["2025-11-13"]>=500


def test_no_fabricated_full_year_if_last_source_stops_nov_06():
    parts,events=synthetic_source()
    for stock in frozen.TICKERS:
        raw=parts[f"raw/{stock}.csv"].decode("utf-8").replace(
            "2026-11-06","2026-11-05")
        parts[f"raw/{stock}.csv"]=raw.encode("utf-8")
    with pytest.raises(ValueError,match="coverage changed"):
        m.stock_coverage(parts,events)


def test_zip_source_sha_is_frozen_no_fake_or_accidental_vendor_source():
    with pytest.raises(ValueError,match="SHA mismatch"):
        m.opened_verified_source_zip(b"fake source not a licensed raw archive")


def test_schema_for_event_replay_no_future_trade_pnl_value():
    assert m.EVENT_FIELDS[0]=="signal_date"
    assert "source_volume_multiplier_rules" in m.EVENT_FIELDS
    assert "last_pre_signal_bar" in m.EVENT_FIELDS
    assert "after_cost_variable_duration_net_R_verified" in m.EVENT_FIELDS
    assert "realized_trade_profit" not in m.EVENT_FIELDS
    assert len(m.PATTERNS)==7


def test_source_csv_writer_byte_deterministic_and_unknown_fails_closed():
    rows=[{"A":"year1","B":38},{"A":"later","B":0}]
    b=m.csv_bytes(rows,("A","B"))
    assert b==m.csv_bytes(rows,("A","B"))
    assert b"year1,38" in b
    rows[1]["future_profit"]=999
    with pytest.raises(ValueError,match="Unexpected one-year field"):
        m.csv_bytes(rows,("A","B"))


def test_observed_three_issuer_cohort_count_is_fingerprint_not_sample_threshold():
    assert m.EXPECTED_EVENTS=={"2330":7,"2317":12,"2603":19}
    assert sum(m.EXPECTED_EVENTS.values())==m.EXPECTED_EVENT_TOTAL
    assert m.EXPECTED_SOURCE_BAR_COUNT*len(frozen.TICKERS)==711
    assert set(m.EXPECTED_EVENTS)==set(frozen.TICKERS)


def test_source_original_is_noncommercial_and_no_code_backtest():
    p=m.__doc__
    assert "NONCOMMERCIAL" in p
    assert "not PnL" in p
    assert "trading" in p.lower() or "after-cost" in p.lower()
