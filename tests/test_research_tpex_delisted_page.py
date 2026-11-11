"""Offline TPEx official public query UI probe and fail-closed tests."""
import hashlib
import urllib.error

import pytest

from research_backtest.tpex_delisted_page_probe import (
    OFFICIAL_PAGE, OfficialRequestError, download_page, run, summarize,
)
from research_backtest.tpex_delisted_page_gate import evaluate


PAGE = """<!doctype html><html lang="zh-TW">
<head><title>終止上櫃公司</title><script src="/assets/delisted.js"></script></head>
<body><h1>終止上櫃公司</h1><form action="/www/zh-tw/mainboard/listed/delisted">
<input name="code" /><select name="year"><option>2026</option></select>
<button>查詢</button></form></body></html>""".encode("utf-8")


class Response:
    def __init__(self, raw=PAGE, final=OFFICIAL_PAGE):
        self.raw, self.final = raw, final
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def geturl(self): return self.final
    def read(self, n): return self.raw[:n]


def test_static_qualified_page_does_not_invent_historical_api():
    result = summarize(PAGE)
    assert result["state"] == "official_query_page_observed"
    assert result["historical_rows_verified"] == 0
    assert result["dynamic_query_api_verified"] is False
    assert result["provider_content_is_search_ui_not_universe"]
    assert result["forms"][0]["input_names"] == ["code", "year"]
    assert result["action_hints_not_approved_endpoints"][0]["value"].endswith("/delisted")


def test_page_without_tpex_marker_or_html_fails_closed():
    with pytest.raises(ValueError):
        summarize(b'{"data":[]}')
    with pytest.raises(ValueError):
        summarize(b"<!doctype html><html><body>Not a TPEx page</body></html>")


def test_cloudflare_522_retried_with_bounded_backoff():
    calls, sleeps = [], []
    def opener(req, timeout):
        calls.append((req.full_url, timeout))
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "temporary", {}, None)
        return Response()
    raw, attempts = download_page(opener=opener, sleeper=sleeps.append, jitter=lambda: 0)
    assert raw == PAGE and attempts == 2
    assert calls == [(OFFICIAL_PAGE, 20), (OFFICIAL_PAGE, 20)]
    assert sleeps == [2.0]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 525])
def test_nonretryable_4xx_and_tls_error_stop(status):
    calls = []
    def opener(req, timeout):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, status, "no", {}, None)
    with pytest.raises(OfficialRequestError) as err:
        download_page(opener=opener, sleeper=lambda _: pytest.fail("Should not retry"))
    assert err.value.attempts == 1 and err.value.status == status
    assert calls == [OFFICIAL_PAGE]


def test_redirect_to_unapproved_url_fails_closed_without_retry():
    with pytest.raises(OfficialRequestError) as err:
        download_page(opener=lambda r, timeout: Response(final="https://other.example/"),
                      sleeper=lambda _: pytest.fail("Redirects must not be retried"))
    assert err.value.kind == "unexpected_redirect"


def test_retry_exhaustion_and_timeout_handling():
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.URLError("timeout")
    with pytest.raises(OfficialRequestError) as err:
        download_page(opener=opener, sleeper=lambda _: None,
                      jitter=lambda: 0, max_attempts=3)
    assert len(calls) == 3 and err.value.kind == "network_retry_exhausted"


def test_official_page_raw_hash_verification_and_review_gate(tmp_path):
    out = tmp_path / "tpex"
    report = run(out, downloader=lambda: (PAGE, 1))
    assert report["state"] == "official_query_page_observed"
    assert report["raw_sha256"] == hashlib.sha256(PAGE).hexdigest()
    result = evaluate(report, out)
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert not result["errors"]
    assert result["data_rows_ingested"] == 0


def test_tampered_source_or_fabricated_quality_flag_fails(tmp_path):
    out = tmp_path / "tpex"
    report = run(out, downloader=lambda: (PAGE, 1))
    report["historic_otc_universe_verified"] = True
    assert evaluate(report, out)["status"] == "STOP_ERROR"
    report["historic_otc_universe_verified"] = False
    (out / "tpex_delisted_page.html").write_bytes(b"replaced")
    assert evaluate(report, out)["status"] == "STOP_ERROR"


def test_unavailable_page_retains_machine_readable_failure(tmp_path):
    out = tmp_path / "tpex"
    def fail():
        raise OfficialRequestError("http_error", 1, 403)
    report = run(out, downloader=fail)
    assert report["state"] == "request_failed"
    assert (out / "quality_report.json").exists()
    assert evaluate(report, out)["status"] == "STOP_ERROR"
