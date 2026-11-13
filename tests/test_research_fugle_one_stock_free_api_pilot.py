"""No-network regressions for exactly-one-Fugle-API request pilot."""
import hashlib
import json
from pathlib import Path

import pytest

from research_backtest import fugle_one_stock_free_api_pilot as m


class FakeResponse:
    def __init__(self, raw, url=None, status=200):
        self.raw = raw
        self.url = url or m.request_url()
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def geturl(self):
        return self.url

    def read(self, n):
        return self.raw[:n]


def json_bytes(payload):
    return json.dumps(payload, sort_keys=True).encode("utf-8")


def test_one_only_exact_short_history_url_and_nonadjusted_daily_shares():
    url = m.request_url()
    assert url.startswith("https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/2330?")
    assert "timeframe=D" in url
    assert "adjusted=false" in url
    assert "sort=asc" in url
    assert "2024-01-02" in url
    assert "2024-08-31" in url
    assert len(m.plan_windows(m.SYMBOL, m.START, m.END)) == 1


def test_offline_fake_is_explicitly_synthetic_and_one_red_2x_spike():
    p = m.fake_response()
    q = m.report(p, source_kind="OFFLINE_SYNTHETIC")
    assert len(p["data"]) == 90
    assert q["priced_rows"] == 90
    assert q["real_API_requests_in_this_execution"] == 0
    assert q["confirmed_red_K_volume_2x_quality_check"]["confirmed_red_K_volume_2x_count"] == 1
    assert q["real_executable_fills_or_strategy_PnL_computed"] is False
    assert q["original_raw_provider_json_uploaded_or_retained"] is False
    assert set(q["all_external_gates"].values()) == {"NOT_VERIFIED"}


def test_one_real_request_in_memory_raw_sha_never_in_output(tmp_path):
    raw = json_bytes(m.fake_response())
    calls = []
    def opener(req, timeout):
        calls.append(req)
        assert timeout == 30
        assert req.get_method() == "GET"
        assert req.get_header("X-api-key") == "0123456789abcdefghijklmn"
        return FakeResponse(raw)
    p, digest, n = m.fetch_once(key="0123456789abcdefghijklmn", opener=opener)
    assert len(calls) == 1
    assert p["symbol"] == m.SYMBOL
    assert digest == hashlib.sha256(raw).hexdigest()
    assert n == len(raw)
    manifest = m.report(p, source_kind="LIVE_ONE_USER_AUTHORIZED_PERSONAL_REQUEST",
                        raw_sha=digest, raw_len=n)
    outputs = m.output(manifest)
    assert set(outputs) == {"metadata_only.json", "quality_gate.json"}
    assert raw not in outputs.values()
    assert b"0123456789abcdefghijklmn" not in b"".join(outputs.values())
    for name,b in outputs.items():
        (tmp_path / name).write_bytes(b)
    assert m.verify_bytes(tmp_path) == manifest


def test_fake_provider_never_interprets_unknown_exchange_as_open():
    p = m.fake_response()
    p["exchange"] = "UNKNOWN"
    with pytest.raises(ValueError, match="exchange"):
        m.report(p, source_kind="OFFLINE_SYNTHETIC")


def test_no_persist_when_zero_volume_or_bad_rows():
    p = m.fake_response()
    p["data"][62]["volume"] = 0
    with pytest.raises(m.StopSource, match="zero-volume"):
        m.report(p, source_kind="OFFLINE_SYNTHETIC")
    p = m.fake_response()
    p["data"][62]["high"] = 1
    with pytest.raises(m.StopSource, match="Malformed"):
        m.report(p, source_kind="OFFLINE_SYNTHETIC")


def test_no_unsafe_signal_on_60_or_fewer_observations():
    p = m.fake_response()
    p["data"] = p["data"][:60]
    with pytest.raises(m.StopSource, match="60 prior"):
        m.report(p, source_kind="OFFLINE_SYNTHETIC")


def test_missing_turnover_blocks_valuation_and_signal():
    p = m.fake_response()
    del p["data"][61]["turnover"]
    with pytest.raises(m.StopSource, match="turnover"):
        m.report(p, source_kind="OFFLINE_SYNTHETIC")


def test_denies_any_response_redirect_and_http_failure():
    raw = json_bytes(m.fake_response())
    with pytest.raises(m.StopSource, match="redirect"):
        m.fetch_once(key="0123456789abcdefghijklmn", opener=lambda req, timeout:
                     FakeResponse(raw, url="https://other.example/something"))
    with pytest.raises(m.StopSource, match="non-200"):
        m.fetch_once(key="0123456789abcdefghijklmn", opener=lambda req, timeout:
                     FakeResponse(raw, status=429))


def test_empty_too_large_or_html_body_fail_closed():
    key = "0123456789abcdefghijklmn"
    for blob in (b"", b"<html>please register</html>", b"{" + b"a" * (m.MAX_RESPONSE_BYTES + 4)):
        with pytest.raises((m.StopSource, ValueError)):
            m.fetch_once(key=key, opener=lambda req, timeout: FakeResponse(blob))


def test_no_key_does_not_call_network():
    calls = []
    for bad in ("", "x", "abcdefghijklmnopqrst\n", "abcd\x00efghijklmnop"):
        with pytest.raises(m.StopSource, match="key"):
            m.fetch_once(key=bad, opener=lambda req, timeout: calls.append(req))
    assert calls == []


def test_duplicate_json_keys_rejected_without_extra_call():
    raw = b'{"symbol":"2330","symbol":"2454"}'
    with pytest.raises(m.StopSource, match="Repeated"):
        m.fetch_once(key="0123456789abcdefghijklmn",
                     opener=lambda req, timeout: FakeResponse(raw))


def test_rejects_snapshot_or_non_day_response_even_with_matching_symbol():
    p = m.fake_response()
    p["timeframe"] = "1"
    with pytest.raises(ValueError, match="timeframe"):
        m.report(p, source_kind="OFFLINE_SYNTHETIC")
    p = m.fake_response()
    p["symbol"] = "0050"
    with pytest.raises(ValueError, match="symbol"):
        m.report(p, source_kind="OFFLINE_SYNTHETIC")


def test_independent_metadata_replay_rejects_tampering_and_false_live_status(tmp_path):
    manifest = m.report(m.fake_response(), source_kind="OFFLINE_SYNTHETIC")
    for name, blob in m.output(manifest).items():
        (tmp_path / name).write_bytes(blob)
    assert m.verify_bytes(tmp_path) == manifest
    altered = dict(manifest)
    altered["real_API_requests_in_this_execution"] = 1
    (tmp_path / "metadata_only.json").write_bytes(m.canonical(altered))
    with pytest.raises(m.StopSource):
        m.verify_bytes(tmp_path)


def test_json_manifest_raw_source_sha_does_not_cause_fake_raw_restore_claim():
    report = m.report(m.fake_response(), source_kind="OFFLINE_SYNTHETIC")
    assert report["quality_status"] == "STOP_REVIEW_REQUIRED"
    gate = json.loads(m.output(report)["quality_gate.json"])
    assert gate["raw_immutable_provider_bytes_retained"] is False
    assert gate["independent_provider_source_bytes_replay_proven"] is False
    assert gate["all_market_issuer_pit_and_net_pnl"] == "NOT_VERIFIED"
