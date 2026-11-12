"""No-network tests for six real-source-anchored 6149 T/T+1 queries."""
import json
import pytest
from research_backtest import tpex_6149_three_signal_asof_status as mod


def body(code="6149",changed="Ｙ",periodic="Ｙ",cycle="030",stopped="",day="2008/06/05"):
    return mod.canonical_json({
        "date":day,"stat":"ok","tables":[{
            "title":"變更交易、分盤交易、管理股票與停止交易資訊",
            "fields":["證券代號","證券名稱","變更交易","分盤交易",
                      "屬管理股票","分盤或管理股票撮合循環時間(分鐘)",
                      "停止交易","財務資訊重點專區"],
            "data":[[code,"禾鴻",changed,periodic,"",cycle,stopped,""]],
        }]
    })


def quote(month="2008/04/01",code="6149"):
    roc="97/04/25" if month=="2008/04/01" else "97/05/12"
    return mod.canonical_json({
        "code":code,"name":"禾鴻","stat":"ok","date":month,
        "tables":[{"data":[[roc,"623","7,500","11.90","12.00","11.50","12.00","0.1","90"]]}]
    })


def test_exact_three_frozen_signals_and_six_session_days():
    assert mod.STOCK_DATES==(
        ("2008-04-25","2008-04-28"),
        ("2008-05-12","2008-05-13"),
        ("2008-06-05","2008-06-06"),
    )
    assert len(mod.STATUS_DAYS)==6
    assert len(mod.MONTHS)==2
    assert mod.MAX_CALLS==8
    assert "code=6149" in mod.url("monthly_quote","2008/04/01")
    with pytest.raises(ValueError):mod.url("status","2008/09/11")
    with pytest.raises(ValueError):mod.url("monthly_quote","2008/06/01")
    with pytest.raises(ValueError):mod.url("all_market","2008/04/01")


def test_official_6149_periodic_and_stop_are_real_status_not_fill():
    p=mod.parse_status(body(), "2008/06/05")
    assert p["state"]=="PERIODIC_AUCTION_ON_QUERIED_DATE"
    assert p["matched"][0]["batch_interval_minutes"]=="030"
    s=mod.parse_status(body(changed="",periodic="",stopped="Ｙ"),"2008/06/05")
    assert s["state"]=="STOPPED_ON_QUERIED_DATE"
    assert mod.parse_status(body(code="6130"),"2008/06/05")["state"]=="NO_6149_ROW_UNCONFIRMED"


def test_date_mismatch_and_unknown_source_fail_closed():
    assert mod.parse_status(body(),"2008/04/25")["state"]=="SOURCE_DATE_MISMATCH_UNVERIFIED"
    assert mod.parse_status(b"not json","2008/06/05")["state"]=="UNPARSEABLE_JSON"
    assert mod.parse_status(mod.canonical_json({"stat":"bad","tables":[]}),
                            "2008/06/05")["state"]=="UNRECOGNIZED_OFFICIAL_STATUS_SHAPE"


def test_company_quote_is_month_and_issuer_specific():
    a=mod.parse_quote(quote(),"2008/04/01")
    assert a["state"]=="OFFICIAL_MONTHLY_QUOTE_DATES_REPLAYED"
    assert a["matched"][0]["trade_volume_thousand_shares"]==623
    assert a["matched"][0]["quoted_open"]==11.9
    assert mod.parse_quote(quote(code="9999"),"2008/04/01")["state"]=="WRONG_CODE_OR_SCHEMA"
    assert mod.parse_quote(quote(),"2008/05/01")["state"]=="NO_FIXED_DATES_QUOTED_UNCONFIRMED"


def test_empty_source_not_relabelled_as_normal():
    o=mod.canonical_json({"date":"2008/06/05","stat":"ok","tables":[{
        "fields":["證券代號","證券名稱","變更交易","分盤交易",
                  "分盤或管理股票撮合循環時間(分鐘)","停止交易"],
        "data":[]} ]})
    assert mod.parse_status(o,"2008/06/05")["state"]=="NO_6149_ROW_UNCONFIRMED"


def test_source_snapshot_replay_provenance_fails_closed():
    with pytest.raises(ValueError,match="three original source ZIP"):
        mod.orig_stock_events(b"fake",b"fake",b"fake")


def test_qa_catches_raw_response_tamper(tmp_path):
    root=tmp_path
    r={"kind":"status","request":"2008/06/05",
        "url":mod.url("status","2008/06/05"),
        "http_status":200,"raw_source_file":"official_original/01.json",
        "sha256":"badsha","bytes":2,"parsed":None}
    p=root/"official_original"
    p.mkdir();(p/"01.json").write_bytes(b"xx")
    m={"original_responses":[r],"performed_requests":1,"source_blocked":False,
       **{k:False for k in mod.NO_PROOF}}
    (root/"manifest.json").write_bytes(mod.canonical_json(m))
    assert mod.verify(root)["status"]=="STOP_ERROR"


def test_underlying_source_keeps_Tplus1_as_expost():
    assert mod.SOURCE_SNAPSHOT_DAY=="2008-04-09"
    assert "PIT" not in mod.STATE
    assert "status" in mod.url("status","2008/06/06") or "chtm" in mod.url("status","2008/06/06")


def test_official_roc_date_matches_frozen_six_source_sessions():
    expected={
        "2008-04-25":"97/04/25",
        "2008-04-28":"97/04/28",
        "2008-05-12":"97/05/12",
        "2008-05-13":"97/05/13",
        "2008-06-05":"97/06/05",
        "2008-06-06":"97/06/06",
    }
    assert {d:mod.roc_from_iso(d) for d in expected}==expected
    assert mod.roc_from_iso("2008-09-10")=="97/09/10"
    with pytest.raises(ValueError):
        mod.roc_from_iso("2008/04/25")


def test_actual_official_roc_quote_join_uses_slash_separator():
    original_quote=mod.parse_quote(quote("2008/04/01"),"2008/04/01")
    assert any(
        r["official_roc_date"]==mod.roc_from_iso("2008-04-25")
        for r in original_quote["matched"]
    )
