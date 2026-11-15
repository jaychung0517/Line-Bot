"""No-network V1.3 TAIEX full-history daily source QA regression tests."""
import hashlib
import json
from datetime import date,timedelta
import pytest
from research_backtest import v13_taiex_spot_index_2022_26_source_acceptance as m

def days():
    d=date(2021,9,1); end=date(2026,11,13)
    ret=[]
    while d<=end:
        if d.weekday()<5:
            ret.append(d.isoformat())
        d+=timedelta(days=1)
    return ret

def source(data=None, *, license_yes=True, provider="FINLAB_LICENSED_EXPORT",
           dataset="taiex_total_index:收盤指數"):
    if data is None: data=[("2021-09-01",16900.),("2022-01-03",18000.)]
    raw=("date,close\n"+"".join(f"{d},{v}\n" for d,v in data)).encode()
    manifest=dict(index_kind="TAIEX_SPOT_PRICE",provider=provider,dataset=dataset,
        authorized_by_owner=license_yes,authorization_reference="OWNER_PRIVATE_LICENSE_RECORD",
        usage_scope="OWNER_PRIVATE_RESEARCH",original_sha256=m.digest(raw),
        date_column="date",close_column="close")
    return raw,manifest

def test_authorized_original_sha_and_vendor_source_are_required():
    raw,manifest=source()
    assert len(m.read_authorized_price_csv(raw,manifest))==2
    bad=dict(manifest,authorized_by_owner=False)
    with pytest.raises(ValueError,match="authorization"):
        m.read_authorized_price_csv(raw,bad)
    bad=dict(manifest,original_sha256="0"*64)
    with pytest.raises(ValueError,match="SHA256"):
        m.read_authorized_price_csv(raw,bad)
    with pytest.raises(ValueError):
        m.read_authorized_price_csv(raw,dict(manifest,
            dataset="TaiwanStockTotalReturnIndex"))
    with pytest.raises(ValueError):
        m.read_authorized_price_csv(raw,dict(manifest,
            usage_scope="PUBLIC_REDISTRIBUTION"))

def test_duplicate_bad_close_and_wrong_columns_fail():
    raw,meta=source([("2022-01-03",100.),("2022-01-03",101.)])
    with pytest.raises(ValueError,match="duplicate"):
        m.read_authorized_price_csv(raw,meta)
    raw,meta=source([("2022-01-03",-5.)])
    with pytest.raises(ValueError,match="Nonfinite"):
        m.read_authorized_price_csv(raw,meta)
    raw,meta=source()
    with pytest.raises(ValueError,match="columns"):
        m.read_authorized_price_csv(raw,dict(meta,close_column="DividendAdjustedPrice"))

def test_private_tradingdate_proxy_sha_and_future_cutoff():
    body=json.dumps({"msg":"success","status":200,
        "data":[{"date":d} for d in days()]+[{"date":"2027-01-03"}]}
    ).encode()
    result=m.calendar_from_finmind_original(body,hashlib.sha256(body).hexdigest())
    assert result[-1]=="2026-11-13"
    assert "2027-01-03" not in result
    with pytest.raises(ValueError,match="SHA"):
        m.calendar_from_finmind_original(body,"0"*64)

def test_no_price_source_is_fail_closed_with_real_calendar_counts():
    cal=days()
    r=m.coverage_report({},cal,issuer="TAIEX_SPOT_PRICE",
        source_status="SOURCE_NOT_PROVIDED")
    assert r["expected_sessions_2022_through_2026_11_13"]>1100
    assert r["observed_matched_sessions"]==0
    assert r["state"]=="STOP_INCOMPLETE_SOURCE_OR_LICENSE"
    assert r["calendar_status"]=="FINMIND_PRIVATE_VENDOR_PROXY_ONLY"
    assert not r["ready_for_market_filter_replay"]

def test_full_vendor_source_is_not_final_without_official_checks():
    calendar=days()
    prices={d:1000.+i for i,d in enumerate(calendar)}
    r=m.coverage_report(prices,calendar,issuer="TAIEX_SPOT_PRICE",
        source_status="OWNER_AUTHORIZED_SHA_VALIDATED")
    assert r["observed_matched_sessions"]==r[
        "expected_sessions_2022_through_2026_11_13"]
    assert r["pre_2022_warmup_sessions_missing"]==0
    assert r["state"]=="STOP_PENDING_OFFICIAL_SESSION_AND_PRICE_CROSSCHECK"
    assert not r["ready_for_market_filter_replay"]

def test_missing_any_one_trading_day_blocks_even_with_official_checks():
    calendar=days()
    prices={d:1000.+i for i,d in enumerate(calendar)}
    prices.pop("2024-06-03")
    r=m.coverage_report(prices,calendar,issuer="TAIEX_SPOT_PRICE",
        source_status="OWNER_AUTHORIZED_SHA_VALIDATED",
        official_session_calendar_verified=True)
    assert r["state"]=="STOP_INCOMPLETE_SOURCE_OR_LICENSE"
    assert r["per_year"]["2024"]["missing"]==1
    assert r["missing_index_dates"]==["2024-06-03"]

def test_only_full_history_plus_authorized_calendar_and_verified_official_spot_checks_can_pass():
    calendar=days()
    prices={d:1000.+i for i,d in enumerate(calendar)}
    checks={}
    for year in range(2022,2027):
        ds=[d for d in calendar if d.startswith(str(year))]
        for day in ds[:2]:
            checks[day]=("OFFICIAL_TWSE_RAW_PRESERVED_SHA",prices[day],"a"*64)
    r=m.coverage_report(prices,calendar,issuer="TAIEX_SPOT_PRICE",
        source_status="OWNER_AUTHORIZED_SHA_VALIDATED",
        official_session_calendar_verified=True,official_spot_checks=checks)
    assert r["state"]=="SOURCE_ACCEPTED_FOR_ASOF_T_INDEX_EMA_RESEARCH"
    assert r["ready_for_market_filter_replay"]
    # A CLI caller never sets these external gate attestations automatically.

def test_price_gap_in_2021_warmup_blocks_index_ema_even_if_all_2022_26_present():
    calendar=days()
    prices={d:1000.+i for i,d in enumerate(calendar)}
    prices.pop(calendar[0])
    r=m.coverage_report(prices,calendar,issuer="TAIEX_SPOT_PRICE",
        source_status="OWNER_AUTHORIZED_SHA_VALIDATED")
    assert r["pre_2022_warmup_sessions_missing"]==1
    assert r["state"]=="STOP_INCOMPLETE_SOURCE_OR_LICENSE"
