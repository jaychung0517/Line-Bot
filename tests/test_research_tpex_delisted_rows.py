"""No-network TPEx official company/deListed first-page POST tests."""
import hashlib
import json
import urllib.error
import urllib.parse

import pytest

from research_backtest.tpex_delisted_rows_probe import (
    URL, PARAMS, DelistAPIError, request, summarize, run,
)
from research_backtest.tpex_delisted_rows_gate import evaluate


DATA = {
    "stat": "ok", "totalCount": 123,
    "tables": [{"fields": ["終止上櫃日期", "證券代號", "公司名稱", "原因", "公告連結"],
                "data": [["114/12/31", "8183", "官方資料測試", "合併", "/official/notice"]]}],
}
JSON_BODY = json.dumps(DATA, ensure_ascii=False).encode("utf-8")


class Response:
    def __init__(self, payload=JSON_BODY, final=URL):
        self.payload, self.final = payload, final
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, n): return self.payload[:n]
    def geturl(self): return self.final


def test_exact_bounded_post_to_official_source():
    observed = []
    def opener(req, timeout):
        observed.append(req)
        assert timeout == 20
        return Response()
    raw, attempts = request(opener=opener)
    assert attempts == 1 and raw == JSON_BODY and len(observed) == 1
    req = observed[0]
    assert req.get_method() == "POST"
    assert req.full_url == URL
    actual = urllib.parse.parse_qs(req.data.decode(), keep_blank_values=True)
    assert {k: v[0] for k, v in actual.items()} == PARAMS
    assert actual["paging-size"] == ["10"]
    assert actual["paging-offset"] == ["0"]


def test_real_columns_remain_uninterpreted_until_independent_review():
    result = summarize(JSON_BODY)
    assert result["state"] == "page_rows_observed"
    assert result["page_records"] == 1 and result["total_count_unverified"] == 123
    assert result["sample_rows_uninterpreted"][0][1] == "8183"
    assert result["point_in_time_verified"] is False
    assert result["full_historical_coverage_verified"] is False


def test_empty_response_not_proof_of_no_historical_delistings():
    body = b'{"stat":"ok","tables":[{"fields":["Date"],"data":[]}]}'
    result = summarize(body)
    assert result["state"] == "no_rows_unverified"
    assert result["page_records"] == 0


def test_beyond_first_ten_rows_rejected():
    payload = json.loads(JSON_BODY)
    payload["tables"][0]["data"] *= 11
    with pytest.raises(ValueError):
        summarize(json.dumps(payload).encode())


def test_non_json_and_unexpected_status_rejected():
    for raw in (b"<html>WAF</html>", b'{"stat":"system unavailable"}',
                b'{"status":"ok"}', b'{"stat":"ok","tables":{}}'):
        with pytest.raises((ValueError, json.JSONDecodeError)):
            summarize(raw)


def test_transient_522_retry():
    attempts, delay = [], []
    def opener(req, timeout):
        attempts.append(True)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "Temporary", {}, None)
        return Response()
    raw, n = request(opener=opener, sleeper=delay.append, jitter=lambda: 0)
    assert raw == JSON_BODY and n == 2 and len(attempts) == 2
    assert delay == [2]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 525])
def test_nonretryable_http_not_repeated(status):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, status, "Denied", {}, None)
    with pytest.raises(DelistAPIError) as err:
        request(opener=opener, sleeper=lambda _: pytest.fail("4xx is not retryable"))
    assert err.value.attempts == 1 and err.value.status == status and len(calls) == 1


def test_mocked_official_response_hash_and_gate(tmp_path):
    root = tmp_path / "data"
    r = run(root, downloader=lambda: (JSON_BODY, 1))
    assert r["state"] == "page_rows_observed"
    assert r["raw_sha256"] == hashlib.sha256(JSON_BODY).hexdigest()
    verdict = evaluate(r, root)
    assert verdict["status"] == "STOP_REVIEW_REQUIRED"
    assert not verdict["errors"]
    assert verdict["verified_first_page_rows"] == 1
    assert not verdict["full_market_backtest_enabled"]


def test_tamper_or_fabricated_coverage_stops(tmp_path):
    root = tmp_path / "data"
    r = run(root, downloader=lambda: (JSON_BODY, 1))
    r["historical_universe_verified"] = True
    assert evaluate(r, root)["status"] == "STOP_ERROR"
    r["historical_universe_verified"] = False
    (root / "first_page_official.json").write_text("tampered")
    assert evaluate(r, root)["status"] == "STOP_ERROR"


def test_api_access_failure_is_not_empty_universe(tmp_path):
    root = tmp_path / "data"
    def blocked():
        raise DelistAPIError("http_error", 1, 403)
    r = run(root, downloader=blocked)
    assert r["state"] == "request_failed" and r["http_status"] == 403
    assert (root / "manifest.json").is_file()
    assert evaluate(r, root)["status"] == "STOP_ERROR"
