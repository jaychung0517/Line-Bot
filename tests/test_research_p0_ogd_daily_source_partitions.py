"""Offline, no market HTTP: original OGD latest-source daily bar partition checks."""
import csv
from decimal import Decimal
import io
import json
from pathlib import Path

import pytest

from research_backtest import p0_ogd_daily_source_partitions as m
from research_backtest import p0_ogd_licensed_daily_market_snapshot as original


def source_payload(spec, *, n=105, month_day="1151112", unpriced=2, bad_ohlc=False):
    keys=spec["fields"]
    records=[]
    for i in range(n):
        row={
            keys["date"]:month_day,
            keys["code"]:f"{3000+i:04d}" if i!=0 else "00411A",
            keys["name"]:f"TEST_SOURCE_{i}",
            keys["open"]:"25.50",keys["high"]:"26.00",
            keys["low"]:"25.00",keys["close"]:"25.75",
            keys["shares"]:"25,000",keys["value"]:"638,000",
        }
        if i<unpriced:
            row[keys["open"]]=row[keys["high"]]=row[keys["low"]]=row[keys["close"]]="----"
            row[keys["shares"]]="0"
            row[keys["value"]]="0"
        if i==n-1 and bad_ohlc:
            row[keys["high"]]="24.00"
        records.append(row)
    return json.dumps(records,ensure_ascii=False).encode("utf-8")


def frozen_source(tmp_path,*,tpex_date="1151112",unpriced=2,bad_ohlc=False):
    p=tmp_path/"source"
    blobs={
        s["id"]:source_payload(
            s,month_day=(tpex_date if s["id"]=="TPEX" else "1151112"),
            unpriced=unpriced,
            bad_ohlc=bad_ohlc,
        ) for s in original.SOURCES
    }
    original.collect(p,downloader=lambda s:(blobs[s["id"]],1),pause=lambda _:None)
    assert original.verify(p)["verified_original_source_sha"] is True
    return p,blobs


def test_numeric_decimal_precision_and_missing_is_null_not_zero():
    assert m.decimal_text("9.1500")=="9.1500"
    assert m.decimal_text("1,234,567",integer=True)=="1234567"
    assert m.decimal_text("----") is None
    for val in ("-2","NaN","Infinity","12.5"):
        with pytest.raises(ValueError):
            m.decimal_text(val,integer=True)
    assert Decimal(m.decimal_text("0.1000")) == Decimal(".1")


def test_four_digits_are_ONLY_shape_not_certified_stock_type():
    spec=original.SOURCES[0]
    raw=json.loads(source_payload(spec))[4]
    row=m.source_row(raw,spec,"a"*64)
    assert row["source_code"]=="3004"
    assert row["code_shape_hint_only"]=="FOUR_ASCII_DIGITS_CANDIDATE_NOT_PROVEN"
    assert row["instrument_type_pit"]=="NOT_VERIFIED"
    assert row["volume_shares_raw"]=="25000"
    assert row["turnover_twd_raw"]=="638000"
    assert row["price_row_state"]=="PRICED_VALID"
    raw[spec["fields"]["code"]]="00679B"
    row=m.source_row(raw,spec,"b"*64)
    assert row["code_shape_hint_only"]=="OTHER_CODE_SHAPE_NOT_SECURITY_CLASS"


def test_tpex_zero_and_unpriced_never_assumed_a_halt():
    spec=original.SOURCES[1]
    raw=json.loads(source_payload(spec))[1]
    row=m.source_row(raw,spec,"a"*64)
    assert row["price_row_state"]=="UNPRICED_OR_UNKNOWN"
    assert row["qa_reason"]=="MISSING_PRICE_OR_NO_VALID_TRADE"
    assert row["open_raw"]==""
    assert row["volume_shares_raw"]=="0"
    assert "HALT" not in row["qa_reason"]


def test_twse_missing_price_but_nonzero_shares_retained_as_uncertainty():
    spec=original.SOURCES[0]
    raw=json.loads(source_payload(spec))[2]
    raw[spec["fields"]["open"]]=""
    raw[spec["fields"]["high"]]=""
    raw[spec["fields"]["low"]]=""
    raw[spec["fields"]["close"]]=""
    row=m.source_row(raw,spec,"c"*64)
    assert row["price_row_state"]=="UNPRICED_OR_UNKNOWN"
    assert row["qa_reason"]=="MISSING_PRICE_WITH_REPORTED_VOLUME"
    assert row["volume_shares_raw"]=="25000"


def test_original_ohlc_inconsistency_is_a_separate_source_exception():
    spec=original.SOURCES[1]
    raw=json.loads(source_payload(spec,bad_ohlc=True))[-1]
    result=m.source_row(raw,spec,"a"*64)
    assert result["price_row_state"]=="SOURCE_DATA_EXCEPTION"
    assert result["qa_reason"]=="INCONSISTENT_OHLC"


def test_both_source_days_normalize_two_separate_immutable_partitions(tmp_path):
    root,blobs=frozen_source(tmp_path)
    x=m.run(root,verify=False)
    assert x["source_day"]=="2026-11-12"
    assert x["total_original_rows"]==210
    assert x["valid_priced_rows"]==206
    assert x["unpriced_and_quality_exceptions"]==4
    assert x["rows_classified_PIT_ordinary"]==0
    assert m.run(root,verify=True)["original_source_replay_verified"] is True
    derived=json.loads((root/"normalized/manifest.json").read_bytes())
    assert derived["total_records"]==210
    assert derived["total_usable_priced_rows"]==206
    assert len(derived["sources"])==2
    assert all(e["source_trade_date"]=="2026-11-12" for e in derived["sources"])
    assert derived["source_original_manifest_sha256"]==m.sha256(
        (root/"manifest.json").read_bytes())
    for e in derived["sources"]:
        p=root/"normalized"/e["derived_csv_path"]
        assert p.exists()
        assert "/market="+e["market"]+"/" in "/"+e["derived_csv_path"]
        assert "/source_sha256="+e["original_source_sha256"][:16]+"/" in "/"+e["derived_csv_path"]
        assert m.sha256(p.read_bytes())==e["derived_csv_sha256"]
        rows=list(csv.DictReader(io.StringIO(p.read_text(encoding="utf8"))))
        assert len(rows)==105
        assert rows[0]["source_code"]=="00411A"
        assert all(r["original_source_sha256"]==e["original_source_sha256"] for r in rows)


def test_deterministic_no_rewrite_of_existing_source_and_partition(tmp_path):
    root,_=frozen_source(tmp_path)
    raw_before={s["id"]:(root/s["file"]).read_bytes() for s in original.SOURCES}
    m.run(root,verify=False)
    assert all((root/s["file"]).read_bytes()==raw_before[s["id"]] for s in original.SOURCES)
    with pytest.raises(FileExistsError,match="overwrite"):
        m.run(root,verify=False)
    assert m.run(root,verify=True)["source_day"]=="2026-11-12"


def test_partition_tamper_fails_byte_exact_replay(tmp_path):
    root,_=frozen_source(tmp_path)
    m.run(root,verify=False)
    p=next((root/"normalized").rglob("daily_bars_raw.csv"))
    p.write_bytes(p.read_bytes()+b"#bad-extra-row")
    with pytest.raises(ValueError,match="replay differs"):
        m.run(root,verify=True)


def test_manifest_tamper_and_missing_normalized_member_fail_closed(tmp_path):
    root,_=frozen_source(tmp_path)
    m.run(root,verify=False)
    p=root/"normalized/manifest.json"
    p.write_bytes(p.read_bytes()+b"\n")
    with pytest.raises(ValueError,match="replay differs"):
        m.run(root,verify=True)


def test_venues_publish_different_source_dates_but_both_valid_days_get_partitioned(tmp_path):
    root,_=frozen_source(tmp_path,tpex_date="1151111")
    result=m.run(root,verify=False)
    assert result["source_day"] is None
    assert result["source_dates_by_market"]=={"TWSE":"2026-11-12","TPEX":"2026-11-11"}
    assert result["both_markets_same_observed_source_day"] is False
    assert result["valid_priced_rows"]==206
    assert m.run(root,verify=True)["source_day"] is None
    expected=[
        "date=2026-11-12/market=TWSE",
        "date=2026-11-11/market=TPEX",
    ]
    actual=[p.as_posix() for p in (root/"normalized").rglob("daily_bars_raw.csv")]
    assert all(any(x in y for y in actual) for x in expected)
    gate=json.loads((root/"normalized/quality_gate.json").read_bytes())
    assert gate["both_markets_same_observed_source_day"] is False
    assert gate["status"]=="STOP_REVIEW_REQUIRED"


def test_single_venue_failure_preserves_only_verified_source_and_no_missing_fake_rows(tmp_path):
    p=tmp_path/"partial"
    def download(spec):
        if spec["id"]=="TPEX":
            raise original.SnapshotError("HTTP_403",1,403)
        return source_payload(spec),1
    original.collect(p,downloader=download,pause=lambda _:None)
    assert original.verify(p)["venues_observed"]==1
    r=m.run(p,verify=False)
    assert r["source_dates_by_market"]=={"TWSE":"2026-11-12"}
    assert r["source_day"] is None
    assert r["total_original_rows"]==105
    assert r["missing_or_failed_venue_sources"][0]["market"]=="TPEX"
    assert m.run(p,verify=True)["valid_priced_rows"]==103
    assert len(list((p/"normalized").rglob("daily_bars_raw.csv")))==1


def test_zero_valid_venues_rejects_admission(tmp_path):
    p=tmp_path/"none"
    original.collect(p,downloader=lambda _spec: (_ for _ in ()).throw(
        original.SnapshotError("HTTP_403",1,403)
    ),pause=lambda _:None)
    with pytest.raises(ValueError,match="No valid"):
        m.make_outputs(p)


def test_original_raw_sha_corruption_rejected_before_derivation(tmp_path):
    root,_=frozen_source(tmp_path)
    p=root/original.SOURCES[0]["file"]
    p.write_bytes(p.read_bytes()+b" ")
    with pytest.raises(ValueError,match="SHA"):
        m.make_outputs(root)


def test_ogd_only_allowed_dataset_ids_source_schema_and_historical_gates():
    assert {s["government_dataset_id"] for s in original.SOURCES}=={"11549","11370"}
    assert m.MAX_NORMALIZED_SOURCE_ROWS==20000
    assert m.SCHEMA.endswith("_V1")
    assert "instrument_type_pit" in m.PARTITION_FIELDS
    assert "volume_shares_raw" in m.PARTITION_FIELDS
    assert "turnover_twd_raw" in m.PARTITION_FIELDS
