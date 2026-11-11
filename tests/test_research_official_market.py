"""No-network tests for TWSE/TPEx official fetch and fail-closed gating."""
import hashlib
import json
import urllib.error

import pytest

from research_backtest.official_market_probe import (
    SOURCES, MAX_ATTEMPTS, SourceRequestError, download_json, run, summarize_raw,
)
from research_backtest.official_market_gate import evaluate


class Response:
    def __init__(self, body=b'[{"Date":"1150101"}]'):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, limit):
        return self.body[:limit]


def test_retry_429_503_and_succeed_without_unbounded_wait():
    calls, delays = [], []
    responses = [
        urllib.error.HTTPError("https://openapi.twse.com.tw/v1/x", 429, "rate", {"Retry-After": "7"}, None),
        urllib.error.HTTPError("https://openapi.twse.com.tw/v1/x", 503, "down", {}, None),
        Response(),
    ]

    def opener(req, timeout):
        calls.append((req.full_url, timeout))
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    body, attempts = download_json(SOURCES[0][1], opener=opener,
                                   sleep=delays.append, jitter=lambda: 0)
    assert attempts == 3 and body == b'[{"Date":"1150101"}]'
    assert delays == [7.0, 4.0]
    assert len(calls) == 3 and calls[0][1] == 20


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_nonretryable_response_stops_immediately(status):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, status, "bad", {}, None)
    with pytest.raises(SourceRequestError) as error:
        download_json(SOURCES[0][1], opener=opener, sleep=lambda _: None)
    assert error.value.attempts == 1
    assert error.value.http_status == status
    assert len(calls) == 1


def test_transient_network_exception_bounded():
    calls, delays = [], []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.URLError("reset")
    with pytest.raises(SourceRequestError) as error:
        download_json(SOURCES[0][1], opener=opener, sleep=delays.append,
                      jitter=lambda: 0, max_attempts=3)
    assert error.value.category == "network_retry_exhausted"
    assert error.value.attempts == 3
    assert len(calls) == 3 and delays == [2.0, 4.0]


def test_503_exhausts_exactly_at_limit():
    attempts = []
    def opener(req, timeout):
        attempts.append(True)
        raise urllib.error.HTTPError(req.full_url, 503, "busy", {}, None)
    with pytest.raises(SourceRequestError) as err:
        download_json(SOURCES[0][1], opener=opener, sleep=lambda _: None,
                      jitter=lambda: 0)
    assert err.value.attempts == MAX_ATTEMPTS
    assert len(attempts) == MAX_ATTEMPTS


def test_allowlisted_https_only():
    for url in ("http://openapi.twse.com.tw/v1/x",
                "https://evil.example.com/v1/x",
                "https://user:password@openapi.twse.com.tw/v1/x"):
        with pytest.raises(ValueError):
            download_json(url, opener=lambda *_args, **_kwargs: Response())


def test_json_shape_is_explicit_not_naively_empty():
    assert summarize_raw(b'[{"Date":"1150101"}]')["state"] == "observed"
    assert summarize_raw(b'[]')["state"] == "empty_not_verified"
    assert summarize_raw(b'{"data": [{"Date":"1150101"}]}')["rows"] == 1
    with pytest.raises(ValueError):
        summarize_raw(b'{"stat":"ERROR"}')
    with pytest.raises(ValueError):
        summarize_raw(b'{"data":[3]}')
    with pytest.raises(ValueError):
        summarize_raw(b'{"data":"wrong"}')


def test_full_official_probe_never_approves_pit_without_external_evidence(tmp_path):
    url_calls = []
    def downloader(url):
        url_calls.append(url)
        return b'[{"Date":"1150101","Code":"2330"}]', 2
    report = run(tmp_path / "snapshot", downloader=downloader, sleep=lambda _: None)
    assert len(url_calls) == len(SOURCES) == 6
    assert set(url_calls) == {source[1] for source in SOURCES}
    assert report["official_first"] is True
    assert all(x["sha256"] == hashlib.sha256((tmp_path / "snapshot" / x["file"]).read_bytes()).hexdigest()
               for x in report["sources"])
    assert all(x["attempts"] == 2 for x in report["sources"])
    result = evaluate(report, tmp_path / "snapshot")
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert not result["errors"]
    assert result["next_stage_started"] is False


def test_official_outage_exhausted_then_gate_stops(tmp_path):
    def downloader(url):
        if "TWTAWU" in url:
            raise SourceRequestError("network_retry_exhausted", 5)
        return b'[]', 1
    folder = tmp_path / "snapshot"
    report = run(folder, downloader=downloader, sleep=lambda _: None)
    assert report["sources"][0]["state"] == "request_failed"
    assert report["sources"][0]["attempts"] == MAX_ATTEMPTS
    result = evaluate(report, folder)
    assert result["status"] == "STOP_ERROR"
    assert any("twse_halt_notices" in msg for msg in result["errors"])


def test_tampered_official_response_never_passes(tmp_path):
    folder = tmp_path / "snapshot"
    report = run(folder, downloader=lambda url: (b'[]', 1), sleep=lambda _: None)
    (folder / report["sources"][0]["file"]).write_bytes(b'{"malicious":true}')
    assert evaluate(report, folder)["status"] == "STOP_ERROR"


def test_schema_error_never_becomes_no_halts(tmp_path):
    folder = tmp_path / "snapshot"
    report = run(folder, downloader=lambda url: (b'{"stat":"not valid"}', 1),
                 sleep=lambda _: None)
    assert all(item["state"] == "schema_invalid" for item in report["sources"])
    assert evaluate(report, folder)["status"] == "STOP_ERROR"


def test_missing_source_not_silently_accepted(tmp_path):
    folder = tmp_path / "snapshot"
    report = run(folder, downloader=lambda url: (b'[]', 1), sleep=lambda _: None)
    report["sources"].pop()
    assert evaluate(report, folder)["status"] == "STOP_ERROR"


def test_transient_cloudflare_522_retries_then_succeeds():
    calls, delays = [], []
    from research_backtest.official_market_probe import download_json
    response = Response(b'[{"Date":"1150101"}]')
    def opener(req, timeout):
        calls.append(req.full_url)
        if len(calls) < 3:
            raise urllib.error.HTTPError(req.full_url, 522, "origin timed out", {}, None)
        return response
    raw, attempts = download_json(SOURCES[0][1], opener=opener,
                                  sleep=delays.append, jitter=lambda: 0)
    assert raw == b'[{"Date":"1150101"}]'
    assert attempts == 3 and len(calls) == 3 and delays == [2.0, 4.0]


def test_cloudflare_525_tls_error_not_retried():
    calls = []
    from research_backtest.official_market_probe import download_json
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, 525, "TLS handshake failure", {}, None)
    with pytest.raises(SourceRequestError) as error:
        download_json(SOURCES[0][1], opener=opener,
                      sleep=lambda _: pytest.fail("Never retry certificate/TLS failures"))
    assert error.value.http_status == 525 and error.value.attempts == 1
    assert len(calls) == 1
