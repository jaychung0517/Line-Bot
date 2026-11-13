"""TWSE OGD #11543 full published historical delisting event source tests.

Fixtures are synthetic. None of these tests touch licensed providers.
"""
import csv
import io
import json
from datetime import datetime,timezone

import pytest
from research_backtest import p0_twse_ogd11543_full_delisting_events as m


def fixture():
    # Make >100 plausible past years; explicit 6-digit depositary-receipt
    # codes and historical reused code strings NOT silently ordinary shares.
    out=[]
    for i in range(120):
        y=1990+(i%35)
        out.append({
            "DelistingDate":f"{y-1911:03d}/04/{(i%28)+1:02d}",
            "Company":f"TEST_EVENT_{i}",
            "Code":f"{2000+i:04d}" if i%10 else f"{910000+i:06d}",
        })
    # Include actual recent year after 2024, actual 2025
    out.append({"DelistingDate":"114/03/27","Company":"TEST_RECENT","Code":"3454"})
    return json.dumps(out,ensure_ascii=False).encode()


def test_actual_official_source_shape_and_yearly_event_counts():
    rows,counts=m.parse(fixture())
    assert len(rows)==121
    assert counts["source_date_oldest"]=="1990-04-01"
    assert counts["source_date_latest"]=="2025-03-27"
    assert counts["source_expost_events_dated_2006_through_2026"]>0
    assert counts["all_20y_delisted_ordinary_equity_universe_complete"] is False
    assert rows[0]["historical_ordinary_share_verified"] is False
    assert rows[0]["original_known_at_for_historic_signal"] is False
    assert rows[0]["issuer_identity_code_reuse_reconciled"] is False


def test_original_roc_3_digit_and_iso_4_digit_dates():
    assert m.event_date("115/06/23")=="2026-06-23"
    assert m.event_date("099/11/15")=="2010-11-15"
    assert m.event_date("2005-08-31")=="2005-08-31"
    with pytest.raises(ValueError,match="date"):
        m.event_date("115/02/30")


def test_duplicate_event_fail_closed():
    original=json.loads(fixture())
    original[30]=original[29]
    with pytest.raises(ValueError,match="duplicate"):
        m.parse(json.dumps(original,ensure_ascii=False).encode())


def test_code_reuse_is_preserved_as_two_expost_events_without_pit_claim():
    source=json.loads(fixture())
    source[90]["Code"]=source[0]["Code"]
    rows,stats=m.parse(json.dumps(source,ensure_ascii=False).encode())
    assert stats["code_strings_with_multiple_observed_events"]==1
    assert sum(r["source_code"]==source[0]["Code"] for r in rows)==2
    assert all(r["issuer_identity_code_reuse_reconciled"] is False for r in rows)


def test_source_width_shrink_or_mutated_fields_never_accepted():
    raw=json.loads(fixture())
    del raw[3]["DelistingDate"]
    with pytest.raises(ValueError,match="fields changed"):
        m.parse(json.dumps(raw,ensure_ascii=False).encode())
    raw=json.loads(fixture())
    raw[3]["BANG"]="BAD"
    with pytest.raises(ValueError,match="fields changed"):
        m.parse(json.dumps(raw,ensure_ascii=False).encode())


def test_full_historical_source_must_not_be_just_one_recent_screen():
    with pytest.raises(ValueError,match="empty or above"):
        m.parse(json.dumps([{
            "DelistingDate":"115/01/01","Company":"TEST","Code":"3454"
        }]).encode())
    recent=json.loads(fixture())
    for x in recent:x["DelistingDate"]="114/03/27"
    with pytest.raises(ValueError,match="historical eras"):
        m.parse(json.dumps(recent,ensure_ascii=False).encode())


def test_one_licensed_source_request_original_sha_and_byte_exact_replay(tmp_path):
    calls=[]
    def getter():
        calls.append(True)
        return fixture()
    root=tmp_path/"source"
    r=m.make(root,getter=getter,utc=datetime(2026,11,13,tzinfo=timezone.utc))
    assert calls==[True]
    assert r["source_status"]=="VALID_OBSERVED_HISTORIC_EVENTS"
    assert r["government_dataset"]==m.PORTAL
    assert r["dataset_specific_license"]==m.LICENSE_NAME
    assert r["raw_source_sha256"]==m.sha(fixture())
    assert r["source_summary"]["normalized_source_event_count"]==121
    assert m.verify(root)["valid_historic_TWSE_delisting_source"] is True
    rows=list(csv.DictReader(io.StringIO((root/m.DERIVED).read_text())))
    assert len(rows)==121
    assert all(x["original_source_sha256"]==m.sha(fixture()) for x in rows)


def test_tampering_with_original_source_invalidates_replay(tmp_path):
    root=tmp_path/"src"
    m.make(root,getter=fixture)
    p=root/m.ORIGINAL
    p.write_bytes(p.read_bytes()+b"\n")
    with pytest.raises(ValueError,match="SHA"):
        m.verify(root)


def test_tampering_with_derivative_csv_is_detected(tmp_path):
    root=tmp_path/"src"
    m.make(root,getter=fixture)
    p=root/m.DERIVED
    p.write_bytes(p.read_bytes()+b"bad")
    with pytest.raises(ValueError,match="derived"):
        m.verify(root)


def test_source_http_403_persists_failure_not_fake_delisting_zero(tmp_path):
    import urllib.error
    root=tmp_path/"failure"
    def fail():
        raise urllib.error.HTTPError(m.SOURCE,403,"Forbidden",None,None)
    got=m.make(root,getter=fail)
    assert got["source_status"]=="SOURCE_ACCESS_UNAVAILABLE"
    assert not (root/m.ORIGINAL).exists()
    assert not (root/m.DERIVED).exists()
    assert m.verify(root)["valid_historic_TWSE_delisting_source"] is False


def test_source_html_preserved_but_no_issuer_ids_fabricated(tmp_path):
    root=tmp_path/"invalid"
    got=m.make(root,getter=lambda:b"<html>not JSON</html>")
    assert got["source_status"]=="SOURCE_SCHEMA_UNVERIFIED"
    assert (root/m.ORIGINAL).read_bytes()==b"<html>not JSON</html>"
    assert not (root/m.DERIVED).exists()
    assert m.verify(root)["valid_historic_TWSE_delisting_source"] is False


def test_unapproved_redirect_fails_closed():
    class Reply:
        status=200
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def geturl(self):return "https://unlicensed.example.com/rewrite"
        def read(self,_limit):return fixture()
    with pytest.raises(ValueError,match="redirected"):
        m.read_once(opener=lambda *args,**kwargs:Reply())


def test_original_private_csv_contains_no_known_at_or_stable_issuer_fiction():
    rows,_=m.parse(fixture())
    b=m.csv_data(rows)
    assert b"stable_issuer_id" not in b
    assert b"future_price" not in b
    assert m.PORTAL.endswith("/11543")
    assert m.MIN_HISTORICAL_ROWS==100
    assert m.MAX_BYTES==4*1024*1024
