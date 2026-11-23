"""No-network quota regression tests for older stock SOURCE batches (Free token)."""
import json
from pathlib import Path

from research_backtest import p0_finmind_free_year1_hourly_collector as stock


def _source(*args, **kwargs):
    return json.dumps({"status": 200, "data": []}).encode()


def _run(monkeypatch, tmp_path, quota_reader, *, requested=60):
    codes=[f"{i:04d}" for i in range(1000, 1070)]
    monkeypatch.setattr(stock, "seeds", lambda *a: (codes, {"seed": "offline"}))
    calls=[]
    def getter(code, token):
        calls.append(code)
        return _source()
    output=tmp_path/"pilot"
    qa=stock.collect(Path("info.zip"),Path("other.zip"),None,output,
                     "45100000000","registered-token",max_calls=requested,
                     downloader=getter,sleeper=lambda _x: None,
                     quota_reader=quota_reader,quota_recheck_every=20,
                     quota_reserve=100)
    state=json.loads((output/"state"/"state.json").read_text())
    assert stock.verify_batch(output/"batch")["verified_new_codes"]==len(calls)
    assert state["quality_gate"]=="STOP_REVIEW_REQUIRED"
    assert qa["new_stock_source_files_sha_replayed"]==len(calls)
    return qa,calls


def test_global_hourly_ceiling_above_headroom_stops_before_first_source(monkeypatch,tmp_path):
    qa,calls=_run(monkeypatch,tmp_path,lambda _t:{"api_request_limit":600,"user_count":499})
    assert qa["provider_stop_reason"]=="SHARED_FINMIND_TOKEN_QUOTA_RESERVED_STOP"
    assert qa["shared_token_quota_checks"]==1
    assert calls==[]


def test_account_wide_recheck_blocks_after_first_20_even_if_own_rolling_window_has_room(monkeypatch,tmp_path):
    readings=iter([{"api_request_limit":600,"user_count":5},
                   {"api_request_limit":600,"user_count":485}])
    qa,calls=_run(monkeypatch,tmp_path,lambda _t:next(readings))
    assert len(calls)==20
    assert qa["shared_token_quota_checks"]==2
    assert qa["provider_stop_reason"]=="SHARED_FINMIND_TOKEN_QUOTA_RESERVED_STOP"
    assert qa["cumulative_stock_codes_with_source_response"]==20


def test_quota_endpoint_error_does_not_turn_into_unchecked_570_gets(monkeypatch,tmp_path):
    def bad(_):
        raise RuntimeError("provider quota server offline")
    qa,calls=_run(monkeypatch,tmp_path,bad)
    assert calls==[]
    assert qa["provider_stop_reason"]=="SHARED_FINMIND_TOKEN_QUOTA_CHECK_FAILED_STOP"


def test_account_limit_downgrade_or_invalid_counter_fails_closed(monkeypatch,tmp_path):
    qa,calls=_run(monkeypatch,tmp_path,lambda _:{"api_request_limit":300,"user_count":210})
    assert calls==[]
    assert qa["provider_stop_reason"]=="SHARED_FINMIND_TOKEN_QUOTA_RESERVED_STOP"


def test_under_quota_can_download_multiple_blocks_without_provider_network(monkeypatch,tmp_path):
    qa,calls=_run(monkeypatch,tmp_path,lambda _:{"api_request_limit":600,"user_count":10},requested=45)
    assert len(calls)==45
    assert qa["shared_token_quota_checks"]==3
    assert qa["provider_stop_reason"]=="BATCH_BUDGET_REACHED"
