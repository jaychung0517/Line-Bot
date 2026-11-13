"""Offline source-admission tests: 3 explicit TWSE/TPEx OGD ex-rights sources."""
import json
from datetime import datetime,timezone
import urllib.error

import pytest

from research_backtest import p0_exrights_ogd_three_source_snapshots as m


def sample(spec,*,n=3,date="1151116"):
    if spec["dataset_id"]=="89748":
        return json.dumps([
            {
                "Date":date,
                "Code":f"2{i+330:03d}",
                "Name":f"TEST_{i}",
                "Exdividend":"息",
                "StockDividendRatio":"0",
                "SubscriptionRatio":"",
                "CashDividend":"1.2000",
            } for i in range(n)
        ],ensure_ascii=False).encode()
    return json.dumps([
        {
            "除權息日期":date,
            "代號":f"3{i+330:03d}",
            "名稱":f"TEST_{i}",
            "現金股利":"0.950",
            "每仟股無償配股":"10",
            "除權息參考價":"20.50",
        } for i in range(n)
    ],ensure_ascii=False).encode()


def test_date_roc_and_source_date_unambiguous_calendar():
    assert m.parse_source_day("1151116")=="2026-11-16"
    assert m.parse_source_day("115/11/16")=="2026-11-16"
    assert m.parse_source_day("2026-11-16")=="2026-11-16"
    assert m.parse_source_day("115/02/30") is None
    assert m.parse_source_day("0") is None


def test_exact_three_dataset_specific_open_licenses_no_other_endpoint():
    assert {s["dataset_id"] for s in m.SOURCES}=={"89748","11633","11634"}
    assert len({s["url"] for s in m.SOURCES})==3
    assert len({s["filename"] for s in m.SOURCES})==3
    assert m.LICENSE_URL.endswith("/license")
    assert m.LICENSE_NAME.startswith("政府資料開放")
    assert all(s["portal"].endswith(s["dataset_id"]) for s in m.SOURCES)


def test_twse_source_price_fields_are_NOT_realized_entitlements():
    s=m.SOURCES[0]
    q=m.record_inventory(sample(s,n=3),s)
    assert q["records"]==3
    assert q["source_date_key"]=="Date"
    assert q["source_code_key"]=="Code"
    assert q["parsed_calendar_event_date_min"]=="2026-11-16"
    assert q["distinct_source_code_strings"]==3
    assert q["individual_historical_stock_cash_receipt_proven"] is False
    assert q["historic_company_entitlement_announcement_asof_T_proven"] is False


def test_tpex_schema_not_forcibly_mapped_as_twse():
    for s in m.SOURCES[1:]:
        q=m.record_inventory(sample(s),s)
        assert q["source_date_key"]=="除權息日期"
        assert q["source_code_key"]=="代號"
        assert q["parsed_calendar_event_date_max"]=="2026-11-16"
        assert q["distinct_source_code_strings"]==3


def test_twse_date_ahead_of_retrieval_does_not_assert_source_knowledge_at_event():
    s=m.SOURCES[0]
    q=m.record_inventory(sample(s,date="1151225"),s)
    assert q["parsed_calendar_event_date_max"]=="2026-12-25"
    assert q["data_is_source_event_preview_or_next_day_reference_only"] is True


def test_empty_tpex_next_day_source_does_not_mean_no_historic_exright_events():
    spec=m.SOURCES[1]
    s=m.record_inventory(b"[]",spec)
    assert s["records"]==0
    assert s["empty_snapshot_not_evidence_of_missing_historical_events"] is True
    assert s["parsed_calendar_event_date_min"] is None


def test_source_future_json_non_list_html_or_oversize_never_accepted():
    spec=m.SOURCES[0]
    for b in (b"<html>WAF</html>",b'{"results":[]}',b""):
        with pytest.raises(ValueError):
            m.record_inventory(b,spec)
    with pytest.raises(ValueError):
        m.record_inventory(b"x"*(m.MAX_BYTES+1),spec)


def test_one_request_per_SOURCE_and_original_sha_exact_replay(tmp_path):
    p=tmp_path/"evidence"
    counts=[]
    def fetch(s):
        counts.append(s["dataset_id"])
        return sample(s,n=5)
    o,gate=m.gather(p,fetch=fetch,clock=datetime(2026,11,13,tzinfo=timezone.utc))
    assert counts==["89748","11633","11634"]
    assert len(o["sources"])==3
    assert gate["official_individually_licensed_original_sources_observed"]==3
    assert gate["status"]=="STOP_REVIEW_REQUIRED"
    res=m.replay(p)
    assert res["original_source_SHA_and_rederived_inventory_verified"] is True
    assert res["source_counts"]=={"89748":5,"11633":5,"11634":5}
    assert res["full_company_action_PIT_R_completeness"] is False


def test_tpex_403_and_other_sources_lag_still_preserve_valid_originals(tmp_path):
    p=tmp_path/"partial"
    def fetch(s):
        if s["dataset_id"]=="11633":
            raise urllib.error.HTTPError(s["url"],403,"Forbidden",None,None)
        return sample(s,n=2)
    o,gate=m.gather(p,fetch=fetch)
    assert gate["official_individually_licensed_original_sources_observed"]==2
    assert gate["source_access_or_schema_error_count"]==1
    assert o["sources"][1]["source_state"]=="SOURCE_ACCESS_UNAVAILABLE"
    assert not (p/m.SOURCES[1]["filename"]).exists()
    assert m.replay(p)["source_counts"]=={"89748":2,"11633":None,"11634":2}


def test_schema_invalid_keeps_exact_raw_and_no_normalized_events_fake(tmp_path):
    p=tmp_path/"invalid"
    def fetch(s):
        return b"<html>Access denied</html>" if s["dataset_id"]=="11634" else sample(s,n=2)
    report,_=m.gather(p,fetch=fetch)
    assert report["sources"][2]["source_state"]=="SOURCE_SCHEMA_UNVERIFIED"
    assert (p/m.SOURCES[2]["filename"]).read_bytes()==b"<html>Access denied</html>"
    assert m.replay(p)["source_counts"]["11634"] is None


def test_raw_byte_shrink_or_mutation_detected_by_original_sha(tmp_path):
    p=tmp_path/"raw"
    m.gather(p,fetch=lambda s:sample(s,n=2))
    f=p/m.SOURCES[0]["filename"]
    f.write_bytes(f.read_bytes()+b"\n")
    with pytest.raises(ValueError,match="SHA"):
        m.replay(p)


def test_manifest_change_in_source_OGDL_status_never_accepted(tmp_path):
    p=tmp_path/"rights"
    m.gather(p,fetch=lambda s:sample(s,n=2))
    f=p/"manifest.json"
    o=json.loads(f.read_bytes())
    o["sources"][0]["url"]="https://not-official.example.org/paid"
    f.write_bytes(m.canonical(o))
    with pytest.raises(ValueError,match="source identity"):
        m.replay(p)


def test_preview_date_not_historic_publication_and_not_company_action_payment(tmp_path):
    p=tmp_path/"state"
    m.gather(p,fetch=lambda s:sample(s,n=2))
    gate=json.loads((p/"quality_gate.json").read_bytes())
    assert gate["listed_exrights_2006_2026_complete"]=="NOT_VERIFIED"
    assert gate["OTC_exrights_2006_2026_complete"]=="NOT_VERIFIED"
    assert gate["cash_payment_stock_rights_record_dates"]=="NOT_VERIFIED"
    assert gate["V12_after_cost_realized_R_swing_profit"]=="NOT_COMPUTED"


def test_host_redirect_not_authorized():
    s=m.SOURCES[0]
    class Response:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def geturl(self):return "https://unknown.example.com/dataset"
        def read(self,n):return sample(s)
    with pytest.raises(ValueError,match="Redirect"):
        m.one_public_get(s,opener=lambda *a,**k:Response())
