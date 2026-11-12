"""Offline and fail-closed FSC 103534 annual data source qualification."""
import hashlib
import urllib.error
import pytest
from research_backtest.fsc_ogd103534_twse_annual import (
    URL, DownloadError, annual_year, count, parse, get_one, run)
from research_backtest.fsc_ogd103534_twse_annual_gate import evaluate

RAW = ("""公告日期,年度,初次上市_家數,終止上市_家數
20260617,113,8,2
20260617,115,4,
20260617,114,3,1.0
""").encode("utf-8-sig")


class Response:
    def __init__(self, raw=RAW, url=URL):
        self.raw, self.url = raw, url
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, n): return self.raw[:n]
    def geturl(self): return self.url


@pytest.mark.parametrize("s,y", [("113", 2024), ("2025", 2025),
                                   ("114年度", 2025), ("115年", 2026)])
def test_valid_year(s, y):
    assert annual_year(s) == y


@pytest.mark.parametrize("s", ["", "115/01", "123456", "000", "?", "30"])
def test_invalid_year(s):
    with pytest.raises(ValueError):
        annual_year(s)


def test_aggregate_blank_not_zero_and_integer_looking_float():
    assert count("") is None
    assert count("0") == 0 and count("2.0") == 2
    for s in ["-1", "1.5", "nan", "--"]:
        with pytest.raises(ValueError):
            count(s)


def test_census_coverage_without_fabricated_history():
    d = parse(RAW)
    assert (d["observed_years"], d["first_year"], d["last_year"]) == (3, 2024, 2026)
    assert d["unknown_exit_count_years"] == [2026]
    assert d["known_exit_count_sum"] == 3
    assert d["missing_in_observed_span"] == []
    assert 2006 in d["missing_target_2006_2025"]
    assert 2025 not in d["missing_target_2006_2025"]
    assert d["pit_verified"] is False and d["full_backtest_enabled"] is False


def test_missing_intermediate_year_not_assumed_zero():
    text = RAW.decode("utf-8-sig").replace("20260617,114,3,1.0\n", "")
    assert parse(text.encode())["missing_in_observed_span"] == [2025]


def test_unexpected_html_schema_or_duplicates_stopped():
    for src in [b"", b"<html>blocked</html>", b"year,count\n2025,1\n",
                RAW + b"20260617,2025,4,2\n"]:
        with pytest.raises(ValueError):
            parse(src)


def test_cp950_encoding():
    assert parse(RAW.decode("utf-8-sig").encode("cp950"))["encoding"] == "cp950"


def test_only_one_pinned_licensed_https_get():
    seen = []
    def opener(req, timeout):
        seen.append((req.full_url, timeout, req.get_method()))
        return Response()
    assert get_one(opener=opener) == (RAW, 1)
    assert seen == [(URL, 20, "GET")]


def test_http_522_retry_and_403_no_retry():
    n, delays = [], []
    def opener(req, timeout):
        n.append(1)
        if len(n) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "retry", {}, None)
        return Response()
    assert get_one(opener=opener, sleep=delays.append) == (RAW, 2)
    assert delays == [2]
    n.clear()
    def denied(req, timeout):
        n.append(1)
        raise urllib.error.HTTPError(req.full_url, 403, "blocked", {}, None)
    with pytest.raises(DownloadError):
        get_one(opener=denied, sleep=lambda s: pytest.fail("bad retry"))
    assert len(n) == 1


def test_redirect_rejected():
    with pytest.raises(DownloadError):
        get_one(opener=lambda *a, **kw: Response(url="https://example.org"))


def test_verifiable_raw_and_normalized_shas(tmp_path):
    p = tmp_path / "census"
    m = run(p, downloader=lambda: (RAW, 1))
    assert m["raw_sha256"] == hashlib.sha256(RAW).hexdigest()
    assert evaluate(m, p)["status"] == "STOP_REVIEW_REQUIRED"
    assert evaluate(m, p)["errors"] == []


def test_source_tamper_and_fabricated_pit_not_allowed(tmp_path):
    p = tmp_path / "census"
    m = run(p, downloader=lambda: (RAW, 1))
    m["pit_verified"] = True
    assert evaluate(m, p)["status"] == "STOP_ERROR"
    m["pit_verified"] = False
    (p / "original.csv").write_text("corrupted")
    assert evaluate(m, p)["status"] == "STOP_ERROR"


def test_denial_does_not_mean_no_exits(tmp_path):
    p = tmp_path / "census"
    def denied():
        raise DownloadError("http_error", 1, 403)
    m = run(p, downloader=denied)
    assert m["state"] == "request_failed"
    assert evaluate(m, p)["status"] == "STOP_ERROR"
