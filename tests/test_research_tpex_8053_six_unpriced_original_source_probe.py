"""No-network source-provenance tests for six frozen 8053 unpriced source dates."""
import json
from pathlib import Path

import pytest

from research_backtest import tpex_8053_six_unpriced_original_source_probe as m


def official_month(month="2012/10/01",code="8053",rows=None):
    if rows is None:
        rows=[["101/10/17","0","0","--","--","--","--","0","0"]]
    return m.canon({"code":code,"name":"巨擘","stat":"ok","date":month,
                    "tables":[{"title":"個股日成交資訊","data":rows}]})


def official_status(day="2012/10/17",code="8053",periodic="Ｙ",stopped=""):
    return m.canon({"stat":"ok","date":day,"tables":[{
        "title":"變更交易、分盤交易、管理股票與停止交易資訊",
        "fields":["證券代號","證券名稱","變更交易","分盤交易",
                  "屬管理股票","分盤或管理股票撮合循環時間(分鐘)",
                  "停止交易"],
        "data":[[code,"巨擘","Ｙ",periodic,"","030",stopped]]}]})


def source_only():
    return {"raw_count":1971,"valid_count":1873,"events":194,
            "unpriced_positive_volume":19,"unpriced_zero_volume":79,
            "h5_exposed_events":41,"frozen_six_provider_rows":[
                {"day":d,"source_volume_shares":v,
                 "source_money_provider_units":cash,"source_open":None,
                 "source_close":None} for d,v,cash in m.SAMPLES]}


def test_exact_source_frozen_vol_money_six_and_request_whitelist():
    assert len(m.SAMPLES)==6
    assert len(m.MONTHS)==5
    assert m.N_REQUESTS==11
    assert m.SAMPLES[-1]==("2016-03-11",50,54)
    assert "code=8053" in m.endpoint("quote","2016/03/01")
    assert "afterTrading/chtm" in m.endpoint("status","2014/09/23")
    with pytest.raises(ValueError,match="preregistered"):
        m.endpoint("quote","2016/05/01")
    with pytest.raises(ValueError,match="preregistered"):
        m.endpoint("status","2016/05/11")
    with pytest.raises(ValueError,match="Unapproved"):
        m.endpoint("bulk","2012/10/01")


def test_original_provider_sha_required():
    with pytest.raises(ValueError,match="SHA"):
        m.read_source(b"fabricated")


def test_original_roc_date_and_frozen_month_join():
    assert m.official_roc("2012-10-17")=="101/10/17"
    assert m.official_roc("2016-03-09")=="105/03/09"
    x=m.parse_quote(official_month(),"2012/10/01")
    assert x["classification"]=="OFFICIAL_STOCK_MONTH_QUOTE_ROWS_FOUND"
    assert x["quote"][0]["official_thousand_shares"]==0
    assert x["quote"][0]["official_open"] is None
    # A public 0 *thousand* shares is NOT proof the private source did
    # not contain 200 reported shares, and cannot be promoted to actual fill.
    assert m.SAMPLES[0][1]==200
    assert m.parse_quote(official_month(code="9999"),"2012/10/01")["classification"]=="WRONG_CODE_OR_SCHEMA_UNKNOWN"


def test_two_march_anomaly_dates_both_required_not_one():
    b=official_month("2016/03/01", rows=[
        ["105/03/09","1","1","--","--","--","--","0","0"],
        ["105/03/11","0","0","--","--","--","--","0","0"],
    ])
    x=m.parse_quote(b,"2016/03/01")
    assert x["classification"]=="OFFICIAL_STOCK_MONTH_QUOTE_ROWS_FOUND"
    assert [r["day"] for r in x["quote"]]==["2016-03-09","2016-03-11"]


def test_missing_report_rows_are_unknown_not_halt_or_normal():
    q=m.parse_quote(official_month(rows=[]),"2012/10/01")
    assert q["classification"]=="MISSING_OR_DUPLICATE_SOURCE_QUOTE_DAY_UNKNOWN"
    no=m.parse_status(official_status(code="9999"),"2012/10/17")
    assert no["classification"]=="NO_8053_ROW_SPECIAL_STATUS_UNKNOWN"
    assert no["matches"]==[]


def test_original_special_status_only_that_date():
    x=m.parse_status(official_status(),"2012/10/17")
    assert x["classification"]=="OFFICIAL_PERIODIC_AUCTION_ON_DATE"
    assert x["matches"][0]["batch_minutes"]=="030"
    h=m.parse_status(official_status(periodic="",stopped="Ｙ"),"2012/10/17")
    assert h["classification"]=="OFFICIAL_STOPPED_ON_DATE"
    mismatch=m.parse_status(official_status(day="2012/10/18"),"2012/10/17")
    assert mismatch["classification"]=="SOURCE_DATE_MISMATCH_UNKNOWN"


def test_exact_11_requests_and_original_bytes_replayed(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"read_source",lambda b:source_only())
    def getter(url):
        if "tradingStock" in url:
            period=next(x for x in m.MONTHS if x.replace("/","%2F") in url)
            days=[d for d,_,_ in m.SAMPLES if d[:7].replace("-","/")==period[:7]]
            rows=[[m.official_roc(d),"0","0","--","--","--","--","0","0"] for d in days]
            return 200,official_month(period,rows=rows)
        period=next(x for x in m.DAYS if x.replace("/","%2F") in url)
        return 200,official_status(period,code="9999")
    out=tmp_path/"evidence"
    res=m.collect(b"source",out,getter=getter,sleep=lambda x:None)
    assert res["requests_performed"]==11
    assert res["public_source_blocked"] is False
    assert all(x["classification"] in ("OFFICIAL_STOCK_MONTH_QUOTE_ROWS_FOUND",
             "NO_8053_ROW_SPECIAL_STATUS_UNKNOWN") for x in res["original_public_tpex_response_audit"])
    assert m.verify(b"source",out)["original_public_bytes_and_private_source_verified"]
    raw=out/res["original_public_tpex_response_audit"][0]["source_file"]
    raw.write_bytes(b"mutated")
    assert m.verify(b"source",out)["status"]=="STOP_ERROR"


def test_http_403_or_429_stops_all_further_requests(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"read_source",lambda b:source_only())
    for s in (403,429):
        out=tmp_path/str(s)
        res=m.collect(b"orig",out,getter=lambda url:(s,b""),sleep=lambda x:None)
        assert res["public_source_blocked"] is True
        assert res["requests_performed"]==1
        assert m.verify(b"orig",out)["status"]=="STOP_SOURCE_BLOCKED"
