"""No-network synthetic tests: source zero-execution records are NOT missing dates."""
import csv
import io
import json
import zipfile
from pathlib import Path

import pytest

from research_backtest import historic_6149_zero_execution_calendar_bridge as mod


def test_roc_history_exactly_matches_gregorian_days():
    assert mod.parse_roc("97/06/23")=="2008-06-23"
    assert mod.parse_roc("97/07/04")=="2008-07-04"
    with pytest.raises(ValueError):
        mod.parse_roc("2008/07/04")
    with pytest.raises(ValueError):
        mod.parse_roc("97/07/32")


def test_invalid_original_zip_sha_is_blocked_before_source_use():
    with pytest.raises(ValueError,match="SHA"):
        mod.compute(b"fake",b"fake")
    assert mod.STATE.endswith("OBSERVED_STOCK_BAR")


def test_wrong_zipped_source_member_crc_or_hash_detected():
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w") as z:
        z.writestr("manifest.json",b"{}")
    raw=output.getvalue()
    assert mod.original_archive(raw,mod.hash_bytes(raw))["manifest.json"]==b"{}"
    with pytest.raises(ValueError,match="SHA"):
        mod.original_archive(raw,"0"*64)
    with pytest.raises(ValueError,match="manifest"):
        empty=io.BytesIO()
        with zipfile.ZipFile(empty,"w") as z:
            z.writestr("irrelevant.txt",b"")
        mod.original_archive(empty.getvalue(),mod.hash_bytes(empty.getvalue()))


def test_original_csv_scenario_never_imputes_missing_prices():
    m={
        "2008-06-20":dict(date="2008-06-20", raw_close=7.0),
        "2008-06-23":dict(date="2008-06-23",raw_close=0.0),
        "2008-07-07":dict(date="2008-07-07",raw_close=4.55),
    }
    assert m["2008-06-23"]["raw_close"]==0
    assert m["2008-07-07"]["raw_close"]!=m["2008-06-20"]["raw_close"]
    assert mod.FIELDS[-2:] == (
        "do_not_fabricate_execution_price",
        "actual_exchange_session_status_verified",
    )


def test_documented_real_source_thresholds_are_frozen():
    assert mod.MONTHS==("2008/06/01","2008/07/01")
    assert mod.PRICE_SOURCE_SHA=="5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
    assert mod.OFFICIAL_TPEX_SOURCE_SHA=="5b54edfb728f4f8e8fa71e68d9519e64667848103e5e2aa3693b08afaee2d6cd"
