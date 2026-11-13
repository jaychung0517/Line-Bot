"""Offline OGD31612 listed company dividend RESOLUTION source admissions."""
import csv
from datetime import datetime,timezone
import io
import json

import pytest
from research_backtest import p0_twse_ogd31612_dividend_decisions as m


def fake(rows=110):
    data=[]
    for i in range(rows):
        row={k:"0.0" for k in m.REQUIRED}
        row.update({
            "出表日期":"1150809",
            "公司代號":f"{2000+i//2:04d}" if i%17 else f"{2000+i//2:04d}B",
            "公司名稱":f"TEST_COMPANY_{i//2}",
            "決議（擬議）進度":"董事會決議" if i%2 else "股東會確認",
            "股利年度":"114" if i%2 else "115",
            "股利所屬年(季)度":"第1季" if i%2 else "年度",
            "股利所屬期間":"1140101~1140331" if i%2 else "1150101~1151231",
            "期別":"1",
            "董事會（擬議）股利分派日":"1150311",
            "股東會日期":"" if i%2 else "1150522",
            "股東配發-盈餘分配之現金股利(元/股)":"0.80000000" if i%4 else "0",
            "股東配發-法定盈餘公積發放之現金(元/股)":"0.0",
            "股東配發-資本公積發放之現金(元/股)":"0.05000000",
            "股東配發-盈餘轉增資配股(元/股)":"0.40000000" if i%5==0 else "0",
            "股東配發-法定盈餘公積轉增資配股(元/股)":"0",
            "股東配發-資本公積轉增資配股(元/股)":"0",
            "股東配發-股東配股總股數(股)":"1,000" if i%5==0 else "0",
        })
        data.append(row)
    return json.dumps(data,ensure_ascii=False).encode()


def test_roc_proposal_and_report_and_meeting_time():
    assert m.roc_day("1150809")=="2026-08-09"
    assert m.roc_day("1150522")=="2026-05-22"
    assert m.roc_day("2026-08-09")=="2026-08-09"
    assert m.roc_day("114/05/31")=="2025-05-31"
    assert m.roc_day("") is None
    with pytest.raises(ValueError):
        m.roc_day("1150230")


def test_original_dividend_year_converted_not_assumed_corporate_exdate():
    assert m.fiscal_year("114")=="2025"
    assert m.fiscal_year("2024")=="2024"
    with pytest.raises(ValueError):
        m.fiscal_year("unknown")


def test_money_preserves_exact_decimal_missing_not_zero():
    assert m.money("0.80000000")=="0.80000000"
    assert m.money("12,300.50")=="12300.50"
    assert m.money("")==""
    assert m.money("-")==""
    for invalid in ("nan","Infinity","-0.05","EXDIV"):
        with pytest.raises(ValueError):
            m.money(invalid)


def test_source_events_preserve_stage_and_special_share_type_unknown():
    rows,summary=m.normalize(fake())
    assert len(rows)==110
    assert summary["observed_source_rows"]==110
    assert summary["distinct_source_code_strings"]>40
    assert summary["min_dividend_fiscal_year"]=="2025"
    assert summary["max_dividend_fiscal_year"]=="2026"
    assert summary["source_rows_with_reported_board_proposal_day"]==110
    assert summary["source_rows_with_reported_shareholder_day"]==55
    assert summary["rows_with_any_positive_cash_per_share"]==110
    assert summary["rows_with_any_positive_stock_distribution_per_share"]==22
    assert rows[0]["decision_historically_public_at_reported_board_day_verified"] is False
    assert rows[0]["actual_ex_rights_or_ex_dividend_day_verified"] is False
    assert rows[0]["actual_entitlement_and_payment_recorded"] is False
    assert rows[0]["ordinary_share_PIT_issuer_verified"] is False
    assert any(x["source_security_code"].endswith("B") for x in rows)


def test_odd_source_rows_valid_proposal_without_shareholder_day():
    original=json.loads(fake())
    original[2]["股東會日期"]=""
    r,counts=m.normalize(json.dumps(original,ensure_ascii=False).encode())
    assert counts["source_rows_with_reported_shareholder_day"]==54
    assert len(r)==110


def test_source_field_renamed_or_truncated_refuses_silent_price_entitlement():
    raw=json.loads(fake())
    del raw[0]["股東配發-盈餘分配之現金股利(元/股)"]
    with pytest.raises(ValueError,match="schema changed"):
        m.normalize(json.dumps(raw,ensure_ascii=False).encode())


def test_no_short_only_recent_truncated_dividend_source_admitted():
    with pytest.raises(ValueError,match="implausibly"):
        m.normalize(fake(rows=20))
    with pytest.raises(ValueError,match="full JSON"):
        m.normalize(b"<html>forbidden</html>")


def test_duplicate_company_different_resolutions_not_collapsed():
    raw=json.loads(fake())
    raw[1]["公司代號"]=raw[0]["公司代號"]
    out,summary=m.normalize(json.dumps(raw,ensure_ascii=False).encode())
    assert len(out)==110
    assert summary["observed_source_rows"]==110
    assert len([x for x in out if x["source_security_code"]==raw[0]["公司代號"]])==2


def test_one_licensed_GET_original_sha_and_derived_replay(tmp_path):
    p=tmp_path/"ogd31612"
    calls=[]
    def downloader():
        calls.append("one_get")
        return fake()
    mdata=m.collect(p,getter=downloader,now=datetime(2026,11,13,tzinfo=timezone.utc))
    assert calls==["one_get"]
    assert mdata["source_status"]=="ORIGINAL_AND_DECISION_EVENTS_VERIFIED"
    assert mdata["original_sha256"]==m.sha(fake())
    assert m.verify(p)["source_rows"]==110
    assert m.verify(p)["STOP_REVIEW_REQUIRED"] is True
    cvs=list(csv.DictReader(io.StringIO((p/m.DERIVED).read_text())))
    assert len(cvs)==110
    assert all(x["actual_ex_rights_or_ex_dividend_day_verified"]=="False" for x in cvs)


def test_original_byte_change_detected_even_when_legal_json_remains(tmp_path):
    p=tmp_path/"ogd31612"
    m.collect(p,getter=fake)
    f=p/m.ORIGINAL
    f.write_bytes(f.read_bytes()+b" ")
    with pytest.raises(ValueError,match="SHA"):
        m.verify(p)


def test_original_derived_csv_change_detected(tmp_path):
    p=tmp_path/"ogd31612"
    m.collect(p,getter=fake)
    f=p/m.DERIVED
    f.write_bytes(f.read_bytes()+b"\n")
    with pytest.raises(ValueError,match="replay mismatch"):
        m.verify(p)


def test_provider_403_no_historic_fiction_or_exdate(tmp_path):
    import urllib.error
    def fail():
        raise urllib.error.HTTPError(m.SOURCE,403,"Forbidden",None,None)
    p=tmp_path/"noaccess"
    d=m.collect(p,getter=fail)
    assert d["source_status"]=="SOURCE_ACCESS_UNAVAILABLE"
    assert not (p/m.ORIGINAL).exists()
    assert not (p/m.DERIVED).exists()
    assert m.verify(p)["normalized_source_verified"] is False


def test_provider_html_preserves_raw_but_no_fabricated_cash(tmp_path):
    p=tmp_path/"html"
    data=m.collect(p,getter=lambda:b"<html>blocked</html>")
    assert data["source_status"]=="SOURCE_SCHEMA_OR_CONTENT_UNVERIFIED"
    assert (p/m.ORIGINAL).is_file()
    assert not (p/m.DERIVED).exists()
    assert m.verify(p)["normalized_source_verified"] is False


def test_single_source_endpoint_redirect_blocked():
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def geturl(self):return "https://untrusted.example.org/paid"
        def read(self,n):return fake()
    with pytest.raises(ValueError,match="redirect"):
        m.download_once(opener=lambda *args,**kwargs:Response())


def test_model_cannot_promote_OGD_dividend_DECISION_to_R_cash_entitlement():
    assert "OGD31612" in m.SCHEMA
    assert m.SOURCE.endswith("/opendata/t187ap45_L")
    assert m.PORTAL.endswith("/31612")
    assert m.COLUMNS[-1]=="corporate_action_adjustment_tradeable_R_verified"
    assert m.MAX_BYTES==16*1024*1024
