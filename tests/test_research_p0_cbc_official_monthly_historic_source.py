"""Offline CBC monthly official OGDL source archive integrity/source rights checks."""
import json
import pytest
from datetime import datetime,timezone
from research_backtest import p0_cbc_official_monthly_historic_source as m


def fake():
    return json.dumps({
        "Header":{"Source":"CBC","Matrix":"EG27M01"},
        "DataSet":[
            {"period":"1987-05","Index":"1242.57"},
            {"period":"1987-06","Index":"1288.22"},
            {"period":"2026-10","Index":"27111.24"},
        ],
        "Structure":{"Dimension":["period","Index"]},
    },ensure_ascii=False).encode()


def test_cbc_structured_source_tokens_are_not_pretended_complete():
    measured=m.schema_and_time_coverage(fake())
    assert measured["documented_API_Header_DataSet_Structure_present"]
    assert measured["source_candidate_month_tokens_from_explicit_period_fields"]==3
    assert measured["source_candidate_min_month"]=="1987-05"
    assert measured["source_candidate_max_month"]=="2026-10"
    assert measured["all_1987_through_2026_months_confirmed_by_values"] is False
    assert measured["source_contains_no_per_issuer_daily_OHLCV"]


def test_source_admission_one_request_and_original_sha_replay(tmp_path):
    called=[]
    def fetch():
        called.append(1)
        return fake()
    p=tmp_path/"official"
    manifest=m.create(p,getter=fetch,now=datetime(2026,11,13,tzinfo=timezone.utc))
    assert called==[1]
    assert manifest["source_request_count"]==1
    assert manifest["source_status"]=="STRUCTURED_SOURCE_OBSERVED"
    assert manifest["source_site_open_license"]==m.LICENSE
    assert manifest["government_OGD_dataset_10804"]==m.DATASET
    assert manifest["original_source_sha256"]==m.digest(fake())
    assert m.verify(p)["raw_SHA_verified"] is True
    assert m.verify(p)["full_2006_2026_stock_daily_history"] is False


def test_source_byte_tamper_fails_even_if_json_semantics_survive(tmp_path):
    p=tmp_path/"source"
    m.create(p,getter=fake)
    data=p/m.ORIGINAL
    data.write_bytes(data.read_bytes()+b" ")
    with pytest.raises(ValueError,match="SHA"):
        m.verify(p)


def test_no_access_still_preserves_machine_readable_gate_and_no_fake_rows(tmp_path):
    import urllib.error
    p=tmp_path/"unavailable"
    def offline():
        raise urllib.error.HTTPError(m.SOURCE,403,"Forbidden",None,None)
    report=m.create(p,getter=offline)
    assert report["source_status"]=="SOURCE_ACCESS_UNAVAILABLE"
    assert not (p/m.ORIGINAL).exists()
    assert m.verify(p)["raw_SHA_verified"] is False
    assert m.verify(p)["gate_status"]=="STOP_REVIEW_REQUIRED"


def test_provider_html_and_undocumented_json_persist_original_as_qa_not_complete(tmp_path):
    for label,raw in (("html",b"<html>no API</html>"),
                      ("unknown",b'{"data":[{"time":"2026-10"}]}')):
        p=tmp_path/label
        report=m.create(p,getter=lambda:raw)
        assert report["source_status"]=="SOURCE_SCHEMA_UNVERIFIED"
        assert report["original_source_sha256"]==m.digest(raw)
        assert m.verify(p)["raw_SHA_verified"]
        assert m.verify(p)["coverage"] is None


def test_duplicate_month_tokens_do_not_mean_all_months_available():
    raw=json.dumps({"Header":{},"DataSet":[{"period":"2025-01"}]*40,
                    "Structure":{}}).encode()
    check=m.schema_and_time_coverage(raw)
    assert check["dataset_container_top_level_count"]==40
    assert check["source_candidate_month_tokens_from_explicit_period_fields"]==1
    assert check["all_1987_through_2026_months_confirmed_by_values"] is False


def test_incorrect_license_metadata_fails_closed(tmp_path):
    p=tmp_path/"license"
    m.create(p,getter=fake)
    path=p/"manifest.json"
    o=json.loads(path.read_bytes())
    o["source_site_open_license"]="https://some-other-site.com/license"
    path.write_bytes(m.canonical(o))
    with pytest.raises(ValueError,match="source identity"):
        m.verify(p)


def test_provider_redirect_not_trusted():
    class FakeResponse:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def geturl(self):return "https://example.com/bad"
        def read(self,_):return fake()
    with pytest.raises(ValueError,match="redirected"):
        m.read_one_official(opener=lambda *a,**k:FakeResponse())


def test_over_depth_and_empty_invalid():
    for raw in (b"[]",b'{"Header":{}, "DataSet":[], "Structure":{}}'):
        with pytest.raises(ValueError):
            m.schema_and_time_coverage(raw)


def test_monthly_does_not_count_as_warmup_or_price_series():
    assert "EG27M01" in m.SOURCE
    assert "data.gov.tw/dataset/10804" in m.DATASET
    assert m.MAX_BYTES==8*1024*1024
    assert "PublicStatement" in m.LICENSE
