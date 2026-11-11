"""No-network test cases for bounded TPEx 2025 and ALL first-page filters."""
import hashlib
import json
import urllib.error
import urllib.parse

import pytest

from research_backtest.tpex_delisted_year_probe import (
    FILTERS, URL, YearProbeError, fetch_year, run, summarize_year,
)
from research_backtest.tpex_delisted_year_gate import evaluate


def data(year):
    rows = [["8183", "台灣精星科技", "115-10-01", "合併", "https://mops.twse.com.tw/"]] \
        if year == "ALL" else [["1234", "測試公司", "114-09-05", "終止", "https://mops.twse.com.tw/"]]
    return json.dumps({
        "stat": "ok", "tables": [{"fields": ["股票代號", "公司名稱", "終止上櫃日期",
                                           "終止上櫃原因", "公司資料網址"],
                                  "data": rows, "totalCount": 243}]},
        ensure_ascii=False).encode()


class Response:
    def __init__(self, raw, url=URL):
        self.raw, self.url = raw, url
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def geturl(self): return self.url
    def read(self, n): return self.raw[:n]


def test_only_two_official_selectors_are_allowed():
    assert FILTERS == ("2025", "ALL")
    for s in ("2024", "2010", "2025,ALL", "2025/01/01", ""):
        with pytest.raises(ValueError):
            fetch_year(s, opener=lambda *_a, **_kw: None)


@pytest.mark.parametrize("year", ["2025", "ALL"])
def test_official_post_params_and_one_page_limit(year):
    calls = []
    def opener(req, timeout):
        calls.append(req)
        assert timeout == 20
        return Response(data(year))
    result, attempts = fetch_year(year, opener=opener)
    assert attempts == 1 and result == data(year)
    assert len(calls) == 1 and calls[0].get_method() == "POST"
    assert calls[0].full_url == URL
    args = urllib.parse.parse_qs(calls[0].data.decode(), keep_blank_values=True)
    assert args["date"] == [year] and args["paging-size"] == ["10"]
    assert args["paging-offset"] == ["0"]


def test_explicit_year_and_all_years_are_not_same_as_full_coverage():
    y = summarize_year(data("2025"), "2025")
    a = summarize_year(data("ALL"), "ALL")
    assert y["state"] == a["state"] == "page_rows_observed"
    assert y["table_total_count_unverified"] == 243
    assert a["table_total_count_unverified"] == 243
    assert y["date_preview_iso"] == ["2025-09-05"]
    assert a["date_preview_iso"] == ["2026-10-01"]
    assert not y["full_history_verified"] and not a["full_history_verified"]


def test_misfiltered_2025_date_must_fail():
    with pytest.raises(ValueError):
        summarize_year(data("ALL"), "2025")


@pytest.mark.parametrize("code", [400, 403, 404, 525])
def test_access_denial_or_tls_error_never_retry(code):
    requests = []
    def opener(req, timeout):
        requests.append(req)
        raise urllib.error.HTTPError(req.full_url, code, "error", {}, None)
    with pytest.raises(YearProbeError) as e:
        fetch_year("2025", opener=opener, sleeper=lambda _: pytest.fail("No retry"))
    assert e.value.status == code and e.value.attempts == 1
    assert len(requests) == 1


def test_522_retry_then_succeed():
    calls, delays = [], []
    def opener(req, timeout):
        calls.append(True)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "timeout", {}, None)
        return Response(data("2025"))
    raw, attempts = fetch_year("2025", opener=opener, sleeper=delays.append,
                               jitter=lambda: 0)
    assert attempts == 2 and raw == data("2025") and delays == [2]


def test_two_snapshots_have_independent_hashes_and_safe_gate(tmp_path):
    root = tmp_path / "tpex"
    info = run(root, downloader=lambda year: (data(year), 1), sleeper=lambda _: None)
    assert len(info["filters"]) == 2
    for entry in info["filters"]:
        assert entry["raw_sha256"] == hashlib.sha256(data(entry["filter"])).hexdigest()
    verdict = evaluate(info, root)
    assert verdict["status"] == "STOP_REVIEW_REQUIRED"
    assert verdict["errors"] == [] and not verdict["next_stage_started"]


def test_tamper_and_fabricated_market_coverage_are_rejected(tmp_path):
    root = tmp_path / "tpex"
    info = run(root, downloader=lambda year: (data(year), 1), sleeper=lambda _: None)
    (root / "01_tpex_delisted_ALL.json").write_bytes(b"tampered")
    assert evaluate(info, root)["status"] == "STOP_ERROR"
    (root / "01_tpex_delisted_ALL.json").write_bytes(data("ALL"))
    info["pit_verified"] = True
    assert evaluate(info, root)["status"] == "STOP_ERROR"


def test_request_failure_is_not_zero_year_list(tmp_path):
    root = tmp_path / "tpex"
    def denied(year):
        raise YearProbeError("http_error", 1, 403)
    info = run(root, downloader=denied, sleeper=lambda _: None)
    assert all(item["state"] == "request_failed" for item in info["filters"])
    assert (root / "year_manifest.json").is_file()
    assert evaluate(info, root)["status"] == "STOP_ERROR"
