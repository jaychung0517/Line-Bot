"""One licensed CSV: synthetic/offline source, completeness, integrity tests."""
import hashlib
import urllib.error
import pytest

from research_backtest.fsc_ogd103533_market_monthly import (
    URL, ResourceError, fetch_one, parse, run)
from research_backtest.fsc_ogd103533_market_gate import evaluate

RAW = ("公告日期,年月,上市家數,上櫃家數\n"
       "20260617,11504,1065,892\n"
       "20260617,11505,1067,\n"
       "20260617,11412,1056,878\n").encode("utf-8-sig")


class Resp:
    def __init__(self, content=RAW, url=URL):
        self.content, self.url = content, url
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, n): return self.content[:n]
    def geturl(self): return self.url


def test_historical_month_gaps_and_unknown():
    x = parse(RAW)
    assert x["observed_months"] == 3
    assert (x["first_month"], x["last_month"]) == ("2025-12", "2026-05")
    assert x["missing_months_inside_span"] == 3
    assert x["tpex_count_unknown_months"] == 1
    assert x["rows"][-1]["tpex_count"] is None
    assert 2025 in x["years_2006_2025_without_full_12_months"]
    assert x["full_backtest_enabled"] is False


def test_no_duplicates_wrong_fields_or_fractional_counts():
    for content in (
        RAW + b"20260617,11504,2,3\n", b"a,b\n1,2\n",
        b"<html>403</html>", RAW.decode("utf-8-sig").replace("1065,892", "1.5,892").encode(),
    ):
        with pytest.raises(ValueError):
            parse(content)


def test_one_pinned_https_get_and_redirect_reject():
    called = []
    def op(req, timeout):
        called.append((req.full_url, timeout, req.get_method()))
        return Resp()
    assert fetch_one(opener=op) == (RAW, 1)
    assert called == [(URL, 20, "GET")]
    with pytest.raises(ResourceError):
        fetch_one(opener=lambda req, timeout: Resp(url="https://wrong.example"))


def test_403_stops_and_522_is_bounded_retry():
    seen = []
    def deny(req, timeout):
        seen.append(1)
        raise urllib.error.HTTPError(req.full_url, 403, "deny", {}, None)
    with pytest.raises(ResourceError):
        fetch_one(opener=deny, sleeper=lambda _: pytest.fail("Forbidden retry"))
    assert len(seen) == 1
    seen.clear()
    def later(req, timeout):
        seen.append(1)
        if len(seen) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "retry", {}, None)
        return Resp()
    delays = []
    assert fetch_one(opener=later, sleeper=delays.append,
                     jitter=lambda: 0) == (RAW, 2)
    assert delays == [2]


def test_immutable_raw_and_source_normalization(tmp_path):
    folder = tmp_path / "a"
    m = run(folder, downloader=lambda: (RAW, 1))
    assert m["raw_sha256"] == hashlib.sha256(RAW).hexdigest()
    q = evaluate(m, folder)
    assert q["status"] == "STOP_REVIEW_REQUIRED" and not q["errors"]


def test_original_tampering_or_false_pit_rejected(tmp_path):
    folder = tmp_path / "a"
    m = run(folder, downloader=lambda: (RAW, 1))
    m["full_backtest_enabled"] = True
    assert evaluate(m, folder)["status"] == "STOP_ERROR"
    m["full_backtest_enabled"] = False
    (folder / "original.csv").write_bytes(b"changed")
    assert evaluate(m, folder)["status"] == "STOP_ERROR"


def test_denial_is_not_zero_history(tmp_path):
    folder = tmp_path / "a"
    def denied():
        raise ResourceError("http_error", 1, 403)
    m = run(folder, downloader=denied)
    assert m["state"] == "request_failed"
    assert evaluate(m, folder)["status"] == "STOP_ERROR"
