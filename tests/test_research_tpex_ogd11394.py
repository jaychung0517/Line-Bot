"""Offline synthetic fixtures only; never contact TPEx in regression tests."""
import hashlib
import urllib.error
import pytest
from research_backtest.tpex_ogd11394_applications import (
    URL, ProbeError, parse_date, parse, download, run)
from research_backtest.tpex_ogd11394_gate import evaluate

RAW = ("申請日期,股票代號,公司名稱,股票上櫃買賣日期,備註\n"
       "099/12/01,1234,甲公司,100/01/03,\n"
       "100/02/01,2345,乙公司,,撤回申請\n"
       "101/01/09,1234,甲公司,101/06/20,重新申請\n").encode("utf-8-sig")


class Resp:
    def __init__(self, data=RAW, url=URL):
        self.data, self.url = data, url
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, n): return self.data[:n]
    def geturl(self): return self.url


@pytest.mark.parametrize("date,expected", [
    ("099/12/01", "2010-12-01"), ("101年06月20日", "2012-06-20"),
    ("2025-01-06", "2025-01-06"), ("1140106", "2025-01-06"),
    ("", None), ("未定", None)])
def test_roc_and_iso(date, expected):
    assert parse_date(date) == expected


@pytest.mark.parametrize("date", ["abc", "114/13/01", "114/02/30", "00/00/00"])
def test_bad_date_fails(date):
    with pytest.raises(ValueError):
        parse_date(date)


def test_two_applications_of_one_code_cannot_collapse_to_one_issuer():
    m = parse(RAW)
    assert m["rows_observed"] == 3
    assert m["distinct_code_strings"] == 2
    assert m["codes_with_multiple_application_events"] == 1
    assert m["rows_with_reported_trading_date"] == 2
    assert m["rows_missing_reported_trading_date"] == 1
    assert m["withdrawal_related_note_rows"] == 1
    assert m["years_2006_2025_without_recorded_trading_day"][0] == 2006
    assert m["historical_universe_verified"] is False
    assert m["rows"][0]["historical_member_interval_confirmed"] is False


def test_source_schema_html_and_duplicate_event_rejected():
    for bad in (
        RAW + "099/12/01,1234,甲公司,100/01/03,\n".encode(),
        RAW.replace("股票上櫃買賣日期".encode(), "變更".encode()),
        b"<html>403 forbidden</html>", b"",
    ):
        with pytest.raises(ValueError):
            parse(bad)


def test_bounded_exact_url_and_redirect():
    seen = []
    def opener(req, timeout):
        seen.append((req.full_url, timeout, req.get_method()))
        return Resp()
    assert download(opener=opener) == (RAW, 1)
    assert seen == [(URL, 20, "GET")]
    with pytest.raises(ProbeError):
        download(opener=lambda *_a, **_k: Resp(url="https://unapproved.example"))


def test_transient_522_retry_but_403_does_not_retry():
    calls, pauses = [], []
    def transient(req, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "transient", {}, None)
        return Resp()
    assert download(opener=transient, sleeper=pauses.append, jitter=lambda: 0) == (RAW, 2)
    assert len(calls) == 2 and pauses == [2]
    seen = []
    def blocked(req, timeout):
        seen.append(1)
        raise urllib.error.HTTPError(req.full_url, 403, "forbidden", {}, None)
    with pytest.raises(ProbeError):
        download(opener=blocked, sleeper=lambda _: pytest.fail("403 must not retry"))
    assert seen == [1]


def test_reparse_original_source_and_tamper_guard(tmp_path):
    folder = tmp_path / "source"
    m = run(folder, downloader=lambda: (RAW, 1))
    assert m["original_sha256"] == hashlib.sha256(RAW).hexdigest()
    result = evaluate(m, folder)
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert result["errors"] == []
    m["historical_universe_verified"] = True
    assert evaluate(m, folder)["status"] == "STOP_ERROR"
    m["historical_universe_verified"] = False
    (folder / "normalized.csv").write_bytes(b"forged")
    assert evaluate(m, folder)["status"] == "STOP_ERROR"


def test_403_is_not_empty_history(tmp_path):
    def blocked():
        raise ProbeError("http_error", 1, 403)
    folder = tmp_path / "blocked"
    m = run(folder, downloader=blocked)
    assert m["state"] == "request_failed" and m["http_status"] == 403
    assert evaluate(m, folder)["status"] == "STOP_ERROR"
