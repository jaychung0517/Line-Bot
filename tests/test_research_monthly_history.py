"""No-network regression for official monthly history and its fail-closed gate."""
from __future__ import annotations

import datetime as dt
import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from research_backtest.monthly_history import (
    DownloadError, SAMPLES, fetch, iso_date, parse_month, run, url_for,
)
from research_backtest.monthly_quality_gate import evaluate


class Response:
    def __init__(self, raw):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, n):
        return self.raw[:n]


def raw_sample(market, month):
    y, m = map(int, month.split("-"))
    roc = y - 1911
    one = [f"{roc:03d}/{m:02d}/05", "2,000", "300,000", "100", "110",
           "99", "106", "1", "1,000"]
    if market == "twse":
        return json.dumps({"stat": "OK", "fields": ["日期", "成交股數", "成交金額",
                                                 "開盤價", "最高價", "最低價", "收盤價"],
                           "data": [one]}).encode()
    return json.dumps({"tables": [{"fields": ["日期", "成交張數", "成交仟元", "開盤",
                                             "最高", "最低", "收盤"], "data": [one]}]}).encode()


def test_requested_urls_are_fixed_market_and_month():
    a = url_for("twse", "2330", "2010-01")
    b = url_for("tpex", "6488", "2016-01")
    assert "/rwd/zh/afterTrading/STOCK_DAY" in a
    assert "stockNo=2330" in a and "date=20100101" in a
    assert "/www/zh-tw/afterTrading/tradingStock" in b
    assert "date=2016%2F01%2F01" in b
    for args in (("twse", "2330", "2006-01"), ("twse", "../x", "2025-01"),
                 ("other", "2330", "2025-01"), ("tpex", "6488", "2025-13")):
        with pytest.raises(ValueError):
            url_for(*args)


@pytest.mark.parametrize("value,expected", [
    (" 99/01/04", "2010-01-04"),
    ("114/06/16", "2025-06-16"),
    ("114/01/06*", "2025-01-06"),
    ("2025/01/06", "2025-01-06"),
])
def test_roc_dates(value, expected):
    assert iso_date(value) == expected


def test_twse_traded_row_normalized_to_shares_and_twd():
    data = parse_month(raw_sample("twse", "2025-01"), "twse", "2330", "2025-01")
    assert data["state"] == "observed"
    assert data["invalid_rows"] == 0
    assert data["bars"][0]["date"] == "2025-01-05"
    assert data["bars"][0]["volume_shares"] == 2000
    assert data["bars"][0]["turnover_twd"] == 300000


def test_tpex_lot_and_thousand_twd_conversion():
    data = parse_month(raw_sample("tpex", "2016-01"), "tpex", "6488", "2016-01")
    assert data["state"] == "observed"
    assert data["bars"][0]["volume_shares"] == 2000000
    assert data["bars"][0]["turnover_twd"] == 300000000


def test_invalid_ohlc_is_counted_never_filled():
    p = json.loads(raw_sample("twse", "2025-01"))
    p["data"].append(["114/01/06", "0", "0", "--", "--", "--", "--"])
    result = parse_month(json.dumps(p).encode(), "twse", "2330", "2025-01")
    assert len(result["bars"]) == 1
    assert result["source_rows"] == 2 and result["invalid_rows"] == 1


def test_non_ok_exchange_stat_does_not_forge_empty_market():
    result = parse_month(b'{"stat":"\u67e5\u7121\u8cc7\u6599","data":[]}', "twse", "2330", "2025-01")
    assert result["state"] == "not_available_unverified" and not result["bars"]


def test_retries_network_and_html_then_succeeds():
    calls, delays = [], []
    good = raw_sample("twse", "2025-01")
    responses = [urllib.error.URLError("reset"), Response(b"<html>Blocked</html>"), Response(good)]

    def opener(request, timeout):
        calls.append((request.full_url, timeout))
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    raw, attempts = fetch(url_for("twse", "2330", "2025-01"), opener=opener,
                          sleep=delays.append, jitter=lambda: 0)
    assert raw == good and attempts == 3 and delays == [2.0, 4.0]
    assert len(calls) == 3 and all(c[1] == 20 for c in calls)


def test_http_429_retry_after_and_503():
    delays, calls = [], []
    responses = [
        urllib.error.HTTPError("https://www.twse.com.tw/x", 429, "rate", {"Retry-After": "9"}, None),
        urllib.error.HTTPError("https://www.twse.com.tw/x", 503, "down", {}, None),
        Response(raw_sample("twse", "2025-01"))
    ]

    def opener(_request, timeout):
        calls.append(True)
        x = responses.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    _, attempts = fetch(url_for("twse", "2330", "2025-01"),
                        opener=opener, sleep=delays.append, jitter=lambda: 0)
    assert attempts == 3 and len(calls) == 3 and delays == [9.0, 4.0]


def test_nonretryable_4xx_stops_first_attempt():
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, 403, "no", {}, None)
    with pytest.raises(DownloadError) as err:
        fetch(url_for("twse", "2330", "2025-01"), opener=opener,
              sleep=lambda _: pytest.fail("should not sleep on 403"))
    assert err.value.http_code == 403 and err.value.attempts == 1
    assert len(calls) == 1


def test_transient_network_failure_has_bounded_attempts():
    calls = []
    def opener(request, timeout):
        calls.append(True)
        raise urllib.error.URLError("timeout")
    with pytest.raises(DownloadError) as err:
        fetch(url_for("tpex", "6488", "2016-01"), opener=opener,
              sleep=lambda _: None, jitter=lambda: 0, max_attempts=3)
    assert err.value.category == "network_retry_exhausted"
    assert err.value.attempts == 3 and len(calls) == 3


def test_monthly_file_checkpoints_and_fail_closed_status(tmp_path):
    folder = tmp_path / "monthly"
    calls = []
    def downloader(url):
        calls.append(url)
        parsed = urlsplit(url)
        qs = parse_qs(parsed.query)
        market = "twse" if parsed.hostname == "www.twse.com.tw" else "tpex"
        date = qs["date"][0]
        month = date[:4] + "-" + (date[4:6] if market == "twse" else date[5:7])
        return raw_sample(market, month), 1

    first = run(folder, downloader=downloader, sleep=lambda _: None)
    assert len(calls) == len(SAMPLES) == 6
    assert all(e["state"] == "observed" for e in first["samples"])
    assert all(e["valid_bars"] == 1 and e["cache_status"] == "new_download" for e in first["samples"])
    outcome = evaluate(first, folder)
    assert outcome["status"] == "STOP_REVIEW_REQUIRED"
    assert not outcome["errors"] and outcome["next_stage_started"] is False

    def forbidden(_):
        pytest.fail("All sample raw files should be replayed from local checkpoint")
    second = run(folder, downloader=forbidden, sleep=lambda _: None)
    assert all(e["cache_status"] == "local_checkpoint_replayed" for e in second["samples"])
    assert evaluate(second, folder)["status"] == "STOP_REVIEW_REQUIRED"

    (folder / second["samples"][0]["raw_path"]).write_bytes(b"bad")
    third = run(folder, downloader=forbidden, sleep=lambda _: None)
    assert third["samples"][0]["state"] == "validation_failed"
    assert evaluate(third, folder)["status"] == "STOP_ERROR"


def test_persistent_failure_saves_partial_checkpoint(tmp_path):
    folder = tmp_path / "monthly"
    def downloader(url):
        if "stockNo=2330" in url:
            raise DownloadError("network_retry_exhausted", 5)
        return raw_sample("tpex", "2016-01"), 1
    result = run(folder, downloader=downloader, sleep=lambda _: None,
                 samples=(("twse", "2330", "2016-01"),))
    assert result["samples"][0]["state"] == "request_failed"
    assert (folder / "monthly_manifest.json").exists()
    verdict = evaluate(result, folder, samples=(("twse", "2330", "2016-01"),))
    assert verdict["status"] == "STOP_ERROR"


def test_cloudflare_522_monthly_retry_then_success():
    calls, delays = [], []
    def opener(req, timeout):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "origin timed out", {}, None)
        return Response(raw_sample("twse", "2025-01"))
    raw, attempts = fetch(url_for("twse", "2330", "2025-01"),
                          opener=opener, sleep=delays.append, jitter=lambda: 0)
    assert attempts == 2 and len(calls) == 2 and delays == [2.0]
    assert parse_month(raw, "twse", "2330", "2025-01")["state"] == "observed"
