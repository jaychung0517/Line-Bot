"""No-network qualification of TPEx official linked JS without invented endpoint."""
import hashlib
import urllib.error

import pytest

from research_backtest.tpex_delisted_js_discovery import (
    ASSETS, AssetError, fetch, run, scan,
)
from research_backtest.tpex_delisted_js_gate import evaluate


JS = b'const API_PATTERN="/www/zh-tw/{action}";tables.init({action:"company/deListed",serverPaging:true});'


class Response:
    def __init__(self, raw=JS, url=None):
        self.raw = raw
        self.url = url
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def geturl(self): return self.url or ASSETS[0][1]
    def read(self, n): return self.raw[:n]


def test_cues_are_not_approved_api_routes():
    x = scan(JS)
    assert x["state"] == "javascript_observed"
    assert x["contains_api_pattern"]
    assert x["contains_deListed_action"]
    assert x["route_verified"] is False
    assert x["historical_rows_verified"] == 0
    assert x["cue_count_preview"] > 0


@pytest.mark.parametrize("raw", [b"", b"<html>WAF blocking page</html>",
                                      b"<!DOCTYPE html><html></html>"])
def test_empty_or_html_instead_of_js_is_rejected(raw):
    with pytest.raises(ValueError):
        scan(raw)


def test_allowlist_and_redirects_are_strict():
    with pytest.raises(ValueError):
        fetch("https://www.tpex.org.tw/private/secret", opener=lambda *_a, **_k: None)
    with pytest.raises(AssetError) as e:
        fetch(ASSETS[0][1], opener=lambda req, timeout: Response(url="https://other.example/x"))
    assert e.value.kind == "unapproved_redirect"


def test_transient_522_retry_exponential():
    calls, delays = [], []
    def opener(req, timeout):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "temporary", {}, None)
        return Response(url=req.full_url)
    raw, attempts = fetch(ASSETS[0][1], opener=opener,
                          sleeper=delays.append, jitter=lambda: 0)
    assert raw == JS and attempts == 2 and len(calls) == 2 and delays == [2]


@pytest.mark.parametrize("code", [400, 401, 403, 404, 525])
def test_nonretryable_status_is_immediate(code):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, code, "blocked", {}, None)
    with pytest.raises(AssetError) as exc:
        fetch(ASSETS[0][1], opener=opener,
              sleeper=lambda _: pytest.fail("No retry allowed"))
    assert exc.value.status == code and exc.value.attempts == 1
    assert len(calls) == 1


def test_fixed_inventory_and_fail_closed_observations(tmp_path):
    folder = tmp_path / "public-js"
    calls = []
    def downloader(url):
        calls.append(url)
        return JS, 1
    result = run(folder, downloader=downloader, sleeper=lambda _: None)
    assert tuple(calls) == tuple(url for _, url in ASSETS)
    assert len(result["scripts"]) == 3
    assert all(x["raw_sha256"] == hashlib.sha256(JS).hexdigest()
               for x in result["scripts"])
    verified = evaluate(result, folder)
    assert verified["status"] == "STOP_REVIEW_REQUIRED"
    assert verified["errors"] == []
    assert verified["historical_rows_ingested"] == 0
    assert verified["next_stage_started"] is False


def test_corruption_or_fake_quality_does_not_pass(tmp_path):
    folder = tmp_path / "public-js"
    result = run(folder, downloader=lambda url: (JS, 1), sleeper=lambda _: None)
    (folder / "00_global.js").write_bytes(b"modified")
    assert evaluate(result, folder)["status"] == "STOP_ERROR"
    (folder / "00_global.js").write_bytes(JS)
    result["historical_universe_verified"] = True
    assert evaluate(result, folder)["status"] == "STOP_ERROR"


def test_transient_network_failure_is_not_empty_delisting_list(tmp_path):
    folder = tmp_path / "public-js"
    def downloader(url):
        raise AssetError("network_retry_exhausted", 5)
    result = run(folder, downloader=downloader, sleeper=lambda _: None)
    assert all(x["state"] == "request_failed" for x in result["scripts"])
    assert (folder / "js_manifest.json").is_file()
    assert evaluate(result, folder)["status"] == "STOP_ERROR"
