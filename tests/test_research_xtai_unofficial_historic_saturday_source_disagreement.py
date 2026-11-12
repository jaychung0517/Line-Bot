"""No-network synthetic source guard tests for Apache XTAI candidate calendar.

The SOURCE replay itself runs only in separate standalone research Action with
its pinned dependency; these tests never install/live-query market data.
"""
from io import BytesIO
import json
import zipfile
import pytest

from research_backtest import xtai_unofficial_historic_saturday_source_disagreement as m


def test_reference_licensing_is_separate_from_stock_provider():
    assert m.EXPECTED_XCALS=="4.13.1"
    assert m.LICENSE=="Apache-2.0"
    assert m.LICENSE_URL.endswith("/exchange_calendars/blob/master/LICENSE")
    assert "xtai.py" in m.SOURCE
    assert m.PRICE_SHA=="5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952"
    assert m.INDEX_SHA=="e58e633edba44d6c38bebe35eb38660617f7d374dfd4622fc41fbb8b3a649c92"


def test_reference_calendar_cannot_be_trusted_as_verified_market_sessions():
    assert "CANDIDATE_SESSION_ONLY" in m.QUALITY
    assert m.KNOWN_CASE=="2006-10-14"
    assert "independent_official_historical_venue_open_verified" in m.CODE_FIELDS
    assert "independent_issuer_day_PIT_and_actual_execution_verified" in m.CODE_FIELDS


def test_bad_priced_source_zip_rejected_with_sha_first():
    with pytest.raises(ValueError,match="SHA"):
        m.original_raw_dates(b"fake-original")
    with pytest.raises(ValueError,match="SHA"):
        m.official_current_dates(b"fake-official")
    with pytest.raises(ValueError,match="SHA"):
        m.compute(b"fake",b"fake")


def test_original_inner_filename_checksum_must_be_real():
    with pytest.raises(ValueError,match="SHA"):
        m.inner({},{"path":"unavailable","sha256":"0"*64,"bytes":5})


def test_original_zip_outer_sha_members_and_crc():
    mem=BytesIO()
    with zipfile.ZipFile(mem,"w") as z:
        z.writestr("one.json",b"{}")
    raw=mem.getvalue()
    assert m.archive(raw,m.sha(raw))=={"one.json":b"{}"}
    with pytest.raises(ValueError,match="SHA"):
        m.archive(raw,"f"*64)


def test_unsupported_raw_provider_duplicate_archive_fails_closed():
    mem=BytesIO()
    with zipfile.ZipFile(mem,"w") as z:
        z.writestr("duplicate.csv","first")
        z.writestr("duplicate.csv","second")
    with pytest.raises(ValueError,match="duplicate"):
        m.archive(mem.getvalue(),m.sha(mem.getvalue()))


def test_output_is_date_and_episode_only_not_hidden_private_provider_price():
    assert not set(m.CODE_FIELDS)&{
        "open","high","low","close","volume","Trading_money",
        "gross_return","realized_pnl","broker_fill_price"}
    assert m.YEAR_FIELDS[-1]=="candidate_fully_official_market_calendar_verified"


def test_structured_csv_and_json_deterministically_hashable():
    a=m.csv_blob(("day","suspect_count"),[
        {"day":"2006-10-14","suspect_count":5}])
    assert a==b"day,suspect_count\n2006-10-14,5\n"
    assert m.sha(a)==m.sha(a)
    assert json.loads(m.canon({"scope":"private","status":"STOP_REVIEW_REQUIRED"}))["status"]=="STOP_REVIEW_REQUIRED"
