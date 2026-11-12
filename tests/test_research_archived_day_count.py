"""Six market-day and monthly company sources are synthetic, offline-only."""
import hashlib
import json
from research_backtest.bulk_daily_discovery import SAMPLES,run as daily_run,url_for
from research_backtest.fsc_ogd103533_market_monthly import run as fsc_run
from research_backtest.archived_day_count_audit import (
    compare,run,verify,bar_valid,BULK_HASHES,FSC_SHA)

FSC=("年月,上市家數,上櫃家數\n201001,1,3\n201601,1,3\n202501,1,3\n").encode("utf-8")


def fake_day(market,ticker):
    fields=(["證券代號","開盤價","最高價","最低價","收盤價","成交股數"]
            if market=="twse" else ["代號","開盤","最高","最低","收盤","成交股數"])
    tab={"title":"上市交易行情" if market=="twse" else "上櫃股票行情",
         "fields":fields,"data":[[ticker,"10","11","9","10","1000"],
                                ["1234","--","--","--","--","0"]]}
    tables=[tab] if market=="twse" else [tab,{"title":"管理股票","fields":fields,"data":[]}]
    return json.dumps({"stat":"OK","tables":tables},ensure_ascii=False).encode()


def inputs(tmp_path):
    b,f=tmp_path/"bulk",tmp_path/"fsc"
    raws=[fake_day(m,t) for m,d,t in SAMPLES]
    mapping={url_for(m,d):raws[i] for i,(m,d,t) in enumerate(SAMPLES)}
    daily_run(b,downloader=lambda url:(mapping[url],1),sleep=lambda _:None)
    fsc_run(f,downloader=lambda:(FSC,1))
    return b,f,{"bulk_hashes":tuple(hashlib.sha256(x).hexdigest() for x in raws),
                "fsc_sha":hashlib.sha256(FSC).hexdigest()}


def test_bar_quality_without_halt_inference():
    assert bar_valid(["10","11","9","10","1000"])
    assert not bar_valid(["--","11","9","10","1000"])
    assert not bar_valid(["10","11","9","10","0"])
    assert not bar_valid(["10","9","11","10","1"])


def test_six_day_aggregate_not_coverage(tmp_path):
    b,f,p=inputs(tmp_path)
    m,rows=compare(b,f,**p)
    assert len(rows)==6 and m["four_digit_total"]==12
    assert m["valid_ohlcv_total"]==6 and m["invalid_ohlcv_total"]==6
    assert len(m["count_exceeds_company_months"])==3
    assert all(r["coverage_rate"] is None for r in rows)
    assert m["full_market_backtest_enabled"] is False


def test_replay_and_guard(tmp_path):
    b,f,p=inputs(tmp_path)
    out=tmp_path/"out"
    m=run(b,f,out,**p)
    assert verify(b,f,out,**p)["status"]=="STOP_REVIEW_REQUIRED"
    m["full_market_backtest_enabled"]=True
    (out/"manifest.json").write_text(json.dumps(m))
    assert verify(b,f,out,**p)["status"]=="STOP_ERROR"


def test_wrong_pinned_hashes_refused(tmp_path):
    b,f,p=inputs(tmp_path)
    m=run(b,f,tmp_path/"out",bulk_hashes=BULK_HASHES,fsc_sha=FSC_SHA)
    assert m["state"]=="STOP_ERROR" and "SHA256" in m["error"]


def test_original_and_derived_tampering(tmp_path):
    b,f,p=inputs(tmp_path)
    out=tmp_path/"out"
    run(b,f,out,**p)
    (out/"six_day_counts.csv").write_text("tampered")
    assert verify(b,f,out,**p)["status"]=="STOP_ERROR"
    (b/"raw/00_twse_2010-01-04.json").write_bytes(b"tampered")
    assert verify(b,f,out,**p)["status"]=="STOP_ERROR"
