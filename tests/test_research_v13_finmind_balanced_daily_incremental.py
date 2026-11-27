"""No-network, deterministic incremental balancing & SHA checkpoint controls."""
from datetime import date, datetime, timedelta, timezone
import json
import zipfile
from pathlib import Path
import pytest
from research_backtest import v13_finmind_balanced_daily_incremental as m
from research_backtest import v13_finmind_free_taiex_2021_2026_resumable_collector as spotbase

CODES=[f"{i:04d}" for i in range(1000,2900)]  # 1900 fixture symbols, source-safe


def state_zip(tmp_path,name,data):
    p=tmp_path/f"{name}.zip"
    with zipfile.ZipFile(p,"w") as z:z.writestr("state.json",json.dumps(data))
    return p


def baselines(tmp_path):
    st={"schema":"P0_FINMIND_FREE_YEAR1_FULL_MARKET_CANDIDATES_BATCH_STATE_V1",
        "requested_end":m.BASELINE_END,"codes":CODES,
        "completed":{code:{"state":"ORIGINAL_SOURCE_REPLAYED"} for code in CODES}}
    ix={"schema":spotbase.SCHEMA,"end":m.BASELINE_END,
        "calendar_date_count":1262,"pilot_verified":True,"review_required":{},
        "completed":{**{f"2026-01-{i:02d}":{} for i in range(1,1262) if i<=28},
                       "2026-11-13":{}}}
    # Source completeness must be exactly 1262; historical date strings in
    # synthetic baseline represent immutable source identifiers, not date math.
    dates=[(date(2021,9,1)+timedelta(days=i)).isoformat() for i in range(1261)]
    ix["completed"]={d:{} for d in dates}
    ix["completed"]["2026-11-13"]={}
    return state_zip(tmp_path,"historic_stock",st),state_zip(tmp_path,"historic_spot",ix)


def raw_quote(dataset,day,code,token):
    assert token=="test-secret"
    if dataset==m.SPOT_SOURCE:
        from datetime import datetime as dt, timedelta
        start=dt.fromisoformat(day+"T09:00:00")
        rows=[{"date":(start+timedelta(seconds=i*5)).strftime("%Y-%m-%d %H:%M:%S"),
               "TAIEX":10000.0+i/3241} for i in range(3241)]
        return json.dumps({"status":200,"data":rows}).encode()
    if dataset==m.STOCK_SOURCE:
        return json.dumps({"status":200,"data":[{
            "date":day,"stock_id":code,"open":25,"max":30,"min":24,"close":28,
            "Trading_Volume":5000,"Trading_money":140000}]}).encode()
    raise AssertionError("Unknown dataset")


def safe_quota(token):
    assert token=="test-secret"
    return {"user_count":0,"api_request_limit":600}


def test_first_run_proves_both_historical_baselines_then_one_market_two_stock(tmp_path):
    stock,spot=baselines(tmp_path)
    now=datetime(2026,11,16,12,0,tzinfo=timezone.utc)
    qa=m.collect(tmp_path/"out","1001",stock_base=stock,spot_base=spot,
                 now=now,max_calls=3,token="test-secret",quota_reader=safe_quota,
                 getter=raw_quote,sleeper=lambda _:None)
    assert qa["spot_1330_candidate_days"]==1
    assert qa["stock_code_source_replies"]==2
    assert qa["source_requests_by_type"]=={"stock":2,"spot":1}
    assert qa["stop_reason"]=="BATCH_CALL_CAP_REACHED_WITH_PENDING_SOURCE"
    assert qa["formal_E0_E4_market_filter_allowed"] is False
    assert m.verify(tmp_path/"out")["new_source_requests"]==3
    prior=state_zip(tmp_path,"prior",json.loads((tmp_path/"out/state/state.json").read_text()))
    qa2=m.collect(tmp_path/"out2","1002",previous=prior,now=now,
                  max_calls=2,token="test-secret",quota_reader=safe_quota,getter=raw_quote,sleeper=lambda _:None)
    assert qa2["stock_code_source_replies"]==4
    assert qa2["source_requests_by_type"]=={"spot":0,"stock":2}


def test_closed_market_date_never_gets_stocks_or_marks_holiday(tmp_path):
    stock,spot=baselines(tmp_path)
    logs=[]
    def getter(ds,day,code,token):
        logs.append(ds)
        return b'{"status":200,"data":[]}'
    qa=m.collect(tmp_path/"out","1003",stock_base=stock,spot_base=spot,
                 now=datetime(2026,11,16,12,tzinfo=timezone.utc),
                 max_calls=4,token="test-secret",quota_reader=safe_quota,getter=getter,sleeper=lambda _:None)
    assert qa["spot_1330_candidate_days"]==0
    assert qa["stock_code_source_replies"]==0
    assert qa["index_unknown_dates"]==["2026-11-16"]
    assert all(x==m.SPOT_SOURCE for x in logs)
    assert not qa["source_date_alignment_complete"]


def test_missing_quota_fails_closed_before_provider_get(tmp_path):
    stock,spot=baselines(tmp_path)
    def fail(token):raise RuntimeError("quota unavailable")
    def no_request(*args):raise AssertionError("FinMind GET must not happen")
    qa=m.collect(tmp_path/"out","1004",stock_base=stock,spot_base=spot,
                 now=datetime(2026,11,16,12,tzinfo=timezone.utc),
                 max_calls=10,token="test-secret",quota_reader=fail,getter=no_request,sleeper=lambda _:None)
    assert qa["new_source_requests"]==0
    assert qa["stop_reason"]=="SHARED_TOKEN_USAGE_UNAVAILABLE_STOP"


def test_taiwan_close_barrier_weekends_and_no_future_day():
    assert m.latest_eligible(datetime(2026,11,16,8,tzinfo=timezone.utc)).isoformat()=="2026-11-15"
    assert m.latest_eligible(datetime(2026,11,16,12,tzinfo=timezone.utc)).isoformat()=="2026-11-16"
    assert m.weekdays_after("2026-11-13",m.latest_eligible(datetime(2026,11,16,8,tzinfo=timezone.utc)))==[]


def test_invalid_source_sha_replay_refuses_tamper(tmp_path):
    stock,spot=baselines(tmp_path)
    m.collect(tmp_path/"out","1005",stock_base=stock,spot_base=spot,
              now=datetime(2026,11,16,12,tzinfo=timezone.utc),
              max_calls=2,token="test-secret",quota_reader=safe_quota,getter=raw_quote,sleeper=lambda _:None)
    item=tmp_path/"out/batch/raw/stock/2026-11-16/1000.json"
    item.write_text("garbage")
    with pytest.raises(ValueError,match="SHA"):
        m.verify(tmp_path/"out")


def test_prior_checkpoint_wrong_schema_and_source_identity_blocked(tmp_path):
    stock,spot=baselines(tmp_path)
    prior=state_zip(tmp_path,"bad",{"schema":"other","codes":CODES})
    with pytest.raises(ValueError,match="Wrong daily"):
        m.collect(tmp_path/"out","1006",previous=prior,
                  now=datetime(2026,11,16,12,tzinfo=timezone.utc),
                  token="test-secret",quota_reader=safe_quota,getter=raw_quote,sleeper=lambda _:None)

def test_index_cannot_outrun_backlogged_stocks_by_more_than_two_sessions(tmp_path):
    stock,spot=baselines(tmp_path)
    qa=m.collect(tmp_path/"out","1007",stock_base=stock,spot_base=spot,
                 now=datetime(2026,11,23,12,tzinfo=timezone.utc),
                 max_calls=7,token="test-secret",quota_reader=safe_quota,
                 getter=raw_quote,sleeper=lambda _:None)
    assert qa["candidate_weekdays_after_baseline"]>=6
    assert qa["spot_1330_candidate_days"]==2
    assert qa["stock_code_source_replies"]==5
    assert qa["source_requests_by_type"]=={"spot":2,"stock":5}
    assert qa["market_sessions_ahead_of_stock"]==2
    assert qa["market_lead_limit"]==2
    assert not qa["source_date_alignment_complete"]
    assert m.verify(tmp_path/"out")["spot_1330_candidate_days"]==2


def test_50_request_buffer_halts_before_overusing_shared_free_account(tmp_path):
    stock,spot=baselines(tmp_path)
    def used(token):
        return {"user_count":550,"api_request_limit":600}
    def fail(*args):
        raise AssertionError("Quota guard must prevent any provider source GET")
    qa=m.collect(tmp_path/"out","1008",stock_base=stock,spot_base=spot,
                 now=datetime(2026,11,16,12,tzinfo=timezone.utc),
                 max_calls=8,token="test-secret",quota_reader=used,
                 getter=fail,sleeper=lambda _:None)
    assert qa["new_source_requests"]==0
    assert qa["stop_reason"]=="SHARED_TOKEN_QUOTA_RESERVED_STOP"


def test_unpriced_activity_is_preserved_without_claiming_a_candle():
    raw = json.loads(raw_quote(m.STOCK_SOURCE, "2026-11-16", "1538", "test-secret"))
    row = raw["data"][0]
    row.update(open=0, max=0, min=0, close=0)
    reply = m.stock_parse(json.dumps(raw).encode(), "1538", "2026-11-16")
    assert reply["status"] == m.UNPRICED_STOCK_REPLY
    row["open"] = -1
    with pytest.raises(ValueError, match="Invalid stock source OHLCV"):
        m.stock_parse(json.dumps(raw).encode(), "1538", "2026-11-16")


@pytest.mark.parametrize("zero_activity", [False, True])
def test_previous_unpriced_stock_reply_resumes_without_refetch(tmp_path, zero_activity):
    stock, spot = baselines(tmp_path)
    state = m.verify_baselines(stock, spot)
    day, run, code = "2026-11-16", "1009", CODES[0]
    state["spot"][day] = {"archive_run_id": run}
    raw = json.loads(raw_quote(m.STOCK_SOURCE, day, code, "test-secret"))
    raw["data"][0].update(open=0, max=0, min=0, close=0)
    if zero_activity:
        raw["data"][0].update(Trading_Volume=0, Trading_money=0, Trading_turnover=0)
    raw = json.dumps(raw).encode()
    state["stock_days"][day] = {
        "roster_sha": m.digest(m.canon(state["codes"])),
        "completed": {},
        "review": {code: {"archive_run_id": run, "raw_sha256": m.digest(raw)}},
    }
    prior = state_zip(tmp_path, "previous", state)
    archive = tmp_path / f"{run}.zip"
    member = f"raw/stock/{day}/{code}.json"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(member, raw + b" ")
    now = datetime(2026, 11, 16, 12, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="SHA mismatch"):
        m.collect(tmp_path / "bad", "1010", previous=prior, now=now,
                  review_originals_dir=tmp_path)
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(member, raw)

    def next_symbol(dataset, requested_day, requested_code, token):
        assert requested_code == CODES[1]
        return raw_quote(dataset, requested_day, requested_code, token)

    qa = m.collect(tmp_path / "out", "1010", previous=prior, now=now,
                   review_originals_dir=tmp_path, max_calls=1, token="test-secret",
                   quota_reader=safe_quota, getter=next_symbol)
    assert qa["stock_code_source_replies"] == 2
    assert qa["stock_unpriced_source_replies"] == int(not zero_activity)
    assert qa["stock_zero_activity_source_replies"] == int(zero_activity)
    assert not qa["ordinary_stock_issuer_day_PIT_accepted"]
    assert m.verify(tmp_path / "out")["new_source_requests"] == 1


def test_research_cutoff_prevents_fetching_later_days(tmp_path):
    stock_base, spot_base = baselines(tmp_path)
    now = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)
    prior = None
    for batch in range(4):
        out = tmp_path / f"cutoff-{batch}"
        qa = m.collect(
            out, f"run-{batch}", previous=prior, stock_base=stock_base, spot_base=spot_base,
            now=now, token="test-secret", quota_reader=safe_quota,
            getter=raw_quote, sleeper=lambda _: None, through_date=date(2026, 11, 16),
        )
        prior = state_zip(tmp_path, f"state-{batch}", json.loads((out / "state/state.json").read_text()))
    assert qa["source_through_date"] == "2026-11-16"
    assert qa["spot_1330_candidate_days"] == 1
    assert qa["stock_source_fully_attempted_dates"] == ["2026-11-16"]
    assert m.verify(out)["source_date_alignment_complete"]

    def no_request(*args):
        raise AssertionError("A completed snapshot must not request new source data")

    resumed = m.collect(
        tmp_path / "paused-out", "run-paused", previous=prior, now=now,
        token="test-secret", quota_reader=no_request, getter=no_request,
        through_date=date(2026, 11, 16),
    )
    assert resumed["new_source_requests"] == 0
    assert resumed["source_date_alignment_complete"]

    narrowed_out = tmp_path / "earlier-cutoff"
    narrowed = m.collect(
        narrowed_out, "run-earlier-cutoff", previous=prior, now=now,
        token="test-secret", quota_reader=no_request, getter=no_request,
        through_date=date(2026, 11, 15),
    )
    assert narrowed["candidate_weekdays_after_baseline"] == 0
    assert narrowed["stock_code_source_replies"] == 0
    assert narrowed["spot_1330_candidate_days"] == 0
    assert narrowed["unpaired_market_days"] == []
    assert narrowed["new_source_requests"] == 0
    assert m.verify(narrowed_out)["source_date_alignment_complete"]
    saved = json.loads((narrowed_out / "state/state.json").read_text())
    assert len(saved["stock_days"]["2026-11-16"]["completed"]) == len(CODES)
