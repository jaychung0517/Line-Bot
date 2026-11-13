"""No-network P0 government open dataset source/retention quality tests."""
import json
from pathlib import Path

import pytest

from research_backtest import p0_ogd_licensed_daily_market_snapshot as m


def fixture(spec,*,n=103,date="1151113",bad=0):
    row_spec=spec["fields"]
    records=[]
    for i in range(n):
        row={
            row_spec["date"]:date,
            row_spec["code"]:f"{3000+i:04d}",
            row_spec["name"]:f"Fixture{i}",
            row_spec["open"]:"25.00",
            row_spec["high"]:"26.00",
            row_spec["low"]:"24.50",
            row_spec["close"]:"25.75",
            row_spec["shares"]:"25,000",
            row_spec["value"]:"637,500",
        }
        if i<bad:
            row[row_spec["close"]]="--"
            row[row_spec["shares"]]="0"
        records.append(row)
    return json.dumps(records,ensure_ascii=False).encode()


def test_roc_source_date_uses_actual_calendar_not_iso_inference():
    assert m.roc_day("1151113")=="2026-11-13"
    assert m.roc_day("115/11/13")=="2026-11-13"
    assert m.roc_day("2026-11-13")=="2026-11-13"
    with pytest.raises(ValueError):
        m.roc_day("1150230")


def test_twse_record_schema_and_positive_ohlcv_normalization():
    result=m.normalize_market(fixture(m.SOURCES[0],bad=3),m.SOURCES[0])
    assert result["source_date"]=="2026-11-13"
    assert result["all_security_rows"]==103
    assert result["valid_positive_original_price_and_share_rows"]==100
    assert result["nonpriced_or_no_trade_source_rows"]==3
    assert result["ordinary_share_security_type_PIT_certified"] is False


def test_tpex_record_schema_and_share_volume_unit():
    result=m.normalize_market(fixture(m.SOURCES[1],n=105),m.SOURCES[1])
    assert result["market"]=="TPEX"
    assert result["all_security_rows"]==105
    assert result["zero_share_rows_among_nonpriced"]==0
    assert result["historic_delisted_and_market_universe_complete"] is False


def test_fails_closed_on_duplicate_or_mixed_dates():
    spec=m.SOURCES[0]
    rows=json.loads(fixture(spec))
    rows[-1][spec["fields"]["code"]]=rows[0][spec["fields"]["code"]]
    with pytest.raises(ValueError,match="duplicate"):
        m.normalize_market(json.dumps(rows).encode(),spec)
    rows[-1][spec["fields"]["date"]]="1151112"
    with pytest.raises(ValueError,match="Mixed"):
        m.normalize_market(json.dumps(rows).encode(),spec)


def test_missing_or_renamed_critical_column_refuses_as_complete():
    spec=m.SOURCES[1]
    rows=json.loads(fixture(spec))
    del rows[0][spec["fields"]["value"]]
    with pytest.raises(ValueError,match="fields changed"):
        m.normalize_market(json.dumps(rows).encode(),spec)


def test_never_promote_small_partial_quote_list_as_whole_market():
    spec=m.SOURCES[0]
    with pytest.raises(ValueError,match="plausible full"):
        m.normalize_market(fixture(spec,n=20),spec)
    with pytest.raises(ValueError):
        m.normalize_market(b"<html>FORBIDDEN</html>",spec)


def test_numeric_does_not_turn_missing_volume_into_zero():
    assert m.numeric("--",shares=True) is None
    assert m.numeric("",shares=True) is None
    assert m.numeric("1,000",shares=True)==1000
    with pytest.raises(ValueError):
        m.numeric("-100",shares=True)
    with pytest.raises(ValueError):
        m.numeric("12.5",shares=True)


def test_one_bounded_request_per_venue_and_original_byte_replay(tmp_path):
    raws={s["id"]:fixture(s,n=102) for s in m.SOURCES}
    counters=[]
    def downloader(spec):
        counters.append(spec["id"])
        return raws[spec["id"]],1
    path=tmp_path/"immutable_bounded_source"
    manifest,gate=m.collect(path,downloader=downloader,pause=lambda _:None)
    assert counters==["TWSE","TPEX"]
    assert gate["two_venue_source_snapshots_observed"] is True
    assert gate["two_venue_same_source_date"] is True
    assert gate["historical_daily_BARS_2006_to_2026_complete"] is False
    assert gate["status"]=="STOP_REVIEW_REQUIRED"
    assert m.verify(path)["venues_observed"]==2
    assert manifest["sources"][0]["sha256"]==m.digest(raws["TWSE"])


def test_sha_byte_tamper_detected(tmp_path):
    path=tmp_path/"immutable_source"
    m.collect(path,downloader=lambda s:(fixture(s),1),pause=lambda _:None)
    raw=path/m.SOURCES[0]["file"]
    raw.write_bytes(raw.read_bytes()+b" ")
    with pytest.raises(ValueError,match="SHA"):
        m.verify(path)


def test_partial_provider_failure_persists_first_original_and_fail_closed(tmp_path):
    def downloader(spec):
        if spec["id"]=="TPEX":
            raise m.SnapshotError("HTTP_403",1,403)
        return fixture(spec),1
    p=tmp_path/"partial"
    manifest,gate=m.collect(p,downloader=downloader,pause=lambda _:None)
    assert gate["status"]=="STOP_REVIEW_REQUIRED"
    assert gate["two_venue_source_snapshots_observed"] is False
    assert manifest["sources"][1]["state"]=="SOURCE_REQUEST_FAILED_NOT_ZERO_BARS"
    assert manifest["sources"][1]["http_status"]==403
    assert m.verify(p)["venues_observed"]==1
    assert not (p/m.SOURCES[1]["file"]).exists()


def test_venue_mismatched_dates_never_claim_combined_daily_complete(tmp_path):
    p=tmp_path/"nonmatching_dates"
    def downloader(spec):
        return fixture(spec,date="1151113" if spec["id"]=="TWSE" else "1151112"),1
    _,gate=m.collect(p,downloader=downloader,pause=lambda _:None)
    assert gate["two_venue_source_snapshots_observed"] is True
    assert gate["two_venue_same_source_date"] is False
    assert m.verify(p)["venues_observed"]==2


def test_source_rights_do_not_authorize_other_endpoints_or_bulk_backfill():
    assert len(m.SOURCES)==2
    assert {s["government_dataset_id"] for s in m.SOURCES}=={"11549","11370"}
    assert m.DATASET_SPECIFIC_LICENSE.startswith("政府資料開放授權條款")
    assert m.MAX_ATTEMPTS==2
    assert "delisted" in m.normalize_market(fixture(m.SOURCES[0]),m.SOURCES[0]).keys().__str__()
    assert m.SOURCES[0]["url"].startswith("https://openapi.twse.com.tw/v1/")
    assert m.SOURCES[1]["url"].startswith("https://www.tpex.org.tw/openapi/v1/")
