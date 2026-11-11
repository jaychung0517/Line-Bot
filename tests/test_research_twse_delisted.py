"""No-network TWSE historical delisted-universe and PIT safety regressions."""
from __future__ import annotations

import hashlib
import urllib.error

import pytest

from research_backtest.twse_delisted_probe import (
    URL, ProbeError, download, parse_html, roc_to_iso, run,
)
from research_backtest.twse_delisted_gate import evaluate


HTML = """<!doctype html><html><body><table>
<thead><tr><th>終止上市日期</th><th>公司名稱</th><th>上市編號</th></tr></thead>
<tbody><tr><td>114年07月24日</td><td>新光金</td><td>2888</td></tr>
<tr><td>108年05月13日</td><td>華映</td><td>2475</td></tr>
<tr><td>099年04月01日</td><td>飛信</td><td>3063</td></tr></tbody>
</table></body></html>""".encode("utf-8")


class Response:
    def __init__(self, raw=HTML):
        self.raw = raw
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def read(self, n):
        return self.raw[:n]
    def geturl(self):
        return URL


def test_official_chinese_date_and_delist_rows():
    assert roc_to_iso("099年04月01日") == "2010-04-01"
    assert roc_to_iso("114年07月24日") == "2025-07-24"
    result = parse_html(HTML)
    assert len(result) == 3
    assert result[0]["stock_id"] == "3063"
    assert result[0]["delisted_date"] == "2010-04-01"
    assert result[-1]["stock_id"] == "2888"
    assert all(not r["security_type_verified"] and not r["known_at_event_time"] for r in result)


def test_no_table_or_duplicate_code_date_is_rejected():
    with pytest.raises(ValueError):
        parse_html(b"<html><body>not an official table</body></html>")
    with pytest.raises(ValueError):
        parse_html(HTML.replace(b"</tbody>", b"<tr><td>108\xe5\xb9\xb405\xe6\x9c\x8813\xe6\x97\xa5</td><td>duplicate</td><td>2475</td></tr></tbody>"))


def test_transient_official_522_retry_then_success():
    calls, delays = [], []
    def opener(req, timeout):
        calls.append((req.full_url, timeout))
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "transient", {}, None)
        return Response()
    raw, attempts = download(opener=opener, sleeper=delays.append,
                             jitter=lambda: 0)
    assert raw == HTML and attempts == 2
    assert calls == [(URL, 20), (URL, 20)] and delays == [2.0]


@pytest.mark.parametrize("code", [400, 401, 403, 404, 525])
def test_nonretryable_status_fail_first_request(code):
    calls = []
    def opener(req, timeout):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, code, "fail", {}, None)
    with pytest.raises(ProbeError) as failure:
        download(opener=opener,
                 sleeper=lambda _: pytest.fail("Never sleep for nonretryable HTTP"))
    assert failure.value.code == code and failure.value.attempts == 1
    assert calls == [URL]


def test_bounded_transient_retry_exhaustion():
    calls = []
    def opener(req, timeout):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 503, "busy", {}, None)
    with pytest.raises(ProbeError) as err:
        download(opener=opener, sleeper=lambda _: None, jitter=lambda: 0, max_attempts=3)
    assert len(calls) == 3 and err.value.attempts == 3


def test_official_fixture_manifest_hash_csv_and_review_stop(tmp_path):
    folder = tmp_path / "delisted"
    manifest = run(folder, downloader=lambda: (HTML, 1))
    assert manifest["state"] == "observed"
    assert manifest["observations"] == 3
    assert manifest["years"] == {"2010": 1, "2019": 1, "2025": 1}
    assert manifest["raw_sha256"] == hashlib.sha256(HTML).hexdigest()
    result = evaluate(manifest, folder)
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert not result["errors"]
    assert result["next_stage_started"] is False
    assert manifest["pit_entry_safe"] is False
    assert manifest["tpex_delist_covered"] is False
    assert manifest["ordinary_equity_verified"] is False


def test_tampered_raw_or_csv_blocks(tmp_path):
    folder = tmp_path / "delisted"
    manifest = run(folder, downloader=lambda: (HTML, 1))
    (folder / "delisted_observations.csv").write_text("fake", encoding="utf-8")
    assert evaluate(manifest, folder)["status"] == "STOP_ERROR"
    (folder / "raw_twse_delist.html").write_text("altered", encoding="utf-8")
    assert evaluate(manifest, folder)["status"] == "STOP_ERROR"


def test_http_error_retains_manifest_with_safe_state(tmp_path):
    folder = tmp_path / "delisted"
    def refused():
        raise ProbeError("http_error", 1, 403)
    manifest = run(folder, downloader=refused)
    assert manifest["state"] == "request_failed"
    assert manifest["http_code"] == 403
    assert (folder / "manifest.json").is_file()
    assert evaluate(manifest, folder)["status"] == "STOP_ERROR"


def test_never_approve_ex_post_data_as_t_day_trading_knowledge(tmp_path):
    folder = tmp_path / "delisted"
    manifest = run(folder, downloader=lambda: (HTML, 1))
    manifest["pit_entry_safe"] = True
    assert evaluate(manifest, folder)["status"] == "STOP_ERROR"
