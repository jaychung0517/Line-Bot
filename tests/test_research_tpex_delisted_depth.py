"""No-network five-page official TPEx termination coverage-depth QA tests."""
import hashlib
import json
import urllib.error
import urllib.parse

import pytest

from research_backtest.tpex_delisted_depth import (
    URL, PageError, sample_offsets, fetch_offset, describe, run,
)
from research_backtest.tpex_delisted_depth_gate import evaluate


def response_for(total, offset):
    size = min(10, total - offset)
    rows = []
    for i in range(size):
        rows.append([str(2000 + offset + i), "歷史合成公司",
                     "114-10-01", "終止上櫃", "https://mops.twse.com.tw/"])
    return json.dumps({"stat": "ok", "tables": [{
        "title": "", "fields": ["股票代號", "公司名稱", "終止上櫃日期",
                                "終止上櫃原因", "公司資料網址"],
        "data": rows, "totalCount": total
    }]}, ensure_ascii=False).encode()


class Response:
    def __init__(self, data, url=URL):
        self.data, self.url = data, url
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def geturl(self): return self.url
    def read(self, n): return self.data[:n]


def test_stable_bounded_distribution_without_full_crawl():
    assert sample_offsets(583) == (0, 140, 290, 430, 580)
    assert sample_offsets(25) == (0, 10, 20)
    assert sample_offsets(1) == (0,)
    for invalid in (0, 20001, -1, True, "583"):
        with pytest.raises(ValueError):
            sample_offsets(invalid)


def test_exact_allowlisted_post_params_for_middle_page():
    calls = []
    def opener(req, timeout):
        calls.append(req)
        return Response(response_for(583, 290))
    raw, attempts = fetch_offset(290, opener=opener)
    assert attempts == 1 and raw == response_for(583, 290)
    assert len(calls) == 1 and calls[0].full_url == URL
    assert calls[0].get_method() == "POST"
    params = urllib.parse.parse_qs(calls[0].data.decode(), keep_blank_values=True)
    assert params["date"] == ["ALL"]
    assert params["paging-offset"] == ["290"]
    assert params["paging-size"] == ["10"]


@pytest.mark.parametrize("bad", [1, -10, 20010, True, "50"])
def test_refuse_arbitrary_or_unbounded_offsets(bad):
    with pytest.raises(ValueError):
        fetch_offset(bad, opener=lambda *_args, **_kw: None)


def test_paging_522_temporarily_retries():
    times, delays = [], []
    def opener(req, timeout):
        times.append(True)
        if len(times) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "cloudflare", {}, None)
        return Response(response_for(583, 580))
    data, attempts = fetch_offset(580, opener=opener,
                                  sleeper=delays.append, jitter=lambda: 0)
    assert attempts == 2 and delays == [2]
    assert describe(data)["records_on_page"] == 3


@pytest.mark.parametrize("code", [400, 401, 403, 404, 525])
def test_auth_parameters_tls_fail_without_retry(code):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, code, "bad", {}, None)
    with pytest.raises(PageError) as error:
        fetch_offset(0, opener=opener, sleeper=lambda _: pytest.fail("no retry"))
    assert error.value.status == code and error.value.attempts == 1
    assert len(calls) == 1


def test_five_page_audit_uses_total_to_compute_last_page(tmp_path):
    root = tmp_path / "research"
    calls, delays = [], []
    def downloader(offset):
        calls.append(offset)
        return response_for(583, offset), 1
    info = run(root, downloader=downloader, sleeper=delays.append)
    assert calls == [0, 140, 290, 430, 580]
    assert delays == [1.5] * 4
    assert info["report_total_count_unverified"] == 583
    assert len(info["observations"]) == 5
    assert info["observations"][-1]["records_on_page"] == 3
    for e in info["observations"]:
        assert e["raw_sha256"] == hashlib.sha256(
            response_for(583, e["offset"])).hexdigest()
    result = evaluate(info, root)
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert not result["errors"]
    assert result["next_stage_started"] is False


def test_total_count_disagreement_fails_closed(tmp_path):
    root = tmp_path / "research"
    def downloader(offset):
        return response_for(583 if offset == 0 else 580, offset), 1
    info = run(root, downloader=downloader, sleeper=lambda _: None)
    assert info["observations"][1]["state"] == "schema_unconfirmed"
    assert evaluate(info, root)["status"] == "STOP_ERROR"


def test_tampered_raw_data_or_fake_full_backfill_fail(tmp_path):
    root = tmp_path / "research"
    info = run(root, downloader=lambda off: (response_for(583, off), 1),
               sleeper=lambda _: None)
    (root / "01_offset_00140.json").write_text("tampered")
    assert evaluate(info, root)["status"] == "STOP_ERROR"
    (root / "01_offset_00140.json").write_bytes(response_for(583, 140))
    info["full_pagination_completed"] = True
    assert evaluate(info, root)["status"] == "STOP_ERROR"


def test_incomplete_later_page_refused(tmp_path):
    root = tmp_path / "research"
    def downloader(offset):
        if offset == 140:
            raise PageError("network_retry_exhausted", 5)
        return response_for(583, offset), 1
    info = run(root, downloader=downloader, sleeper=lambda _: None)
    assert len(info["observations"]) == 2
    assert (root / "depth_manifest.json").exists()
    assert evaluate(info, root)["status"] == "STOP_ERROR"
