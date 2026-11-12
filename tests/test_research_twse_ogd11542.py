"""Offline OGD 11542 historical listing dates and safety semantics."""
import hashlib
import urllib.error
import pytest
from research_backtest.twse_ogd11542_listings import URL, SourceError, date_iso, parse, download, run
from research_backtest.twse_ogd11542_gate import evaluate

RAW = ("公司代號,公司簡稱,申請日期,股票上市買賣日期,備註\n"
       "1234,測試公司,113/11/01,114/01/02,測試\n"
       "2345,另一公司,2025/01/03,2025/06/03,\n"
       "3456,未定公司,114/01/01,,\n").encode("utf-8-sig")


class Response:
    def __init__(self, raw=RAW, url=URL):
        self.raw, self.url = raw, url
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, n): return self.raw[:n]
    def geturl(self): return self.url


@pytest.mark.parametrize("text,expected", [
    ("114/01/02", "2025-01-02"),
    ("099年04月01日", "2010-04-01"),
    ("2025/01/02", "2025-01-02"),
    ("1140102", "2025-01-02"),
    ("20250102", "2025-01-02"),
    ("114.01.02", "2025-01-02"),
    ("", None), ("待定", None),
])
def test_dates(text, expected):
    assert date_iso(text) == expected


def test_wrong_date_or_pit_assumptions_fail():
    for item in ("114/02/30", "soon", "00/00/00", "1980/13/40"):
        with pytest.raises(ValueError):
            date_iso(item)


def test_real_source_scope_unknown_listing_day_and_coverage():
    m = parse(RAW)
    assert m["observations"] == 3 and m["dated_rows"] == 2
    assert m["oldest_reported_trade_date"] == "2025-01-02"
    assert m["latest_reported_trade_date"] == "2025-06-03"
    assert m["unknown_first_trade_rows"] == 1
    assert m["years_2006_2025_without_a_row"][-1] == 2024
    assert m["backtest_enabled"] is False and m["tpex_history_verified"] is False


def test_duplicate_unknown_and_invalid_csv_fail():
    cases = (RAW + "1234,重複,114/01/01,114/01/02,\n".encode(),
             RAW.replace("公司代號".encode(), "錯欄".encode()),
             b"<html>blocked</html>", b"")
    for raw in cases:
        with pytest.raises(ValueError):
            parse(raw)


def test_exact_licensed_csv_get_and_redirect_reject():
    seen = []
    def opener(req, timeout):
        seen.append((req.full_url, timeout, req.get_method()))
        return Response()
    assert download(opener=opener) == (RAW, 1)
    assert seen == [(URL, 20, "GET")]
    with pytest.raises(SourceError):
        download(opener=lambda *_args, **_kwargs: Response(url="https://bad.example"))


def test_retry_one_522_and_not_403():
    n, pauses = [], []
    def transient(req, timeout):
        n.append(1)
        if len(n) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "temporary", {}, None)
        return Response()
    assert download(opener=transient, sleeper=pauses.append, jitter=lambda: 0) == (RAW, 2)
    assert pauses == [2]
    n.clear()
    def forbidden(req, timeout):
        n.append(1)
        raise urllib.error.HTTPError(req.full_url, 403, "forbidden", {}, None)
    with pytest.raises(SourceError):
        download(opener=forbidden, sleeper=lambda _: pytest.fail("No 403 retry"))
    assert len(n) == 1


def test_source_sha_and_independent_gate(tmp_path):
    out = tmp_path / "data"
    m = run(out, downloader=lambda: (RAW, 1))
    assert m["original_sha256"] == hashlib.sha256(RAW).hexdigest()
    q = evaluate(m, out)
    assert q["status"] == "STOP_REVIEW_REQUIRED" and q["errors"] == []


def test_tamper_and_false_coverage_claim_rejected(tmp_path):
    out = tmp_path / "data"
    m = run(out, downloader=lambda: (RAW, 1))
    m["historical_universe_verified"] = True
    assert evaluate(m, out)["status"] == "STOP_ERROR"
    m["historical_universe_verified"] = False
    (out / "normalized.csv").write_bytes(b"changed")
    assert evaluate(m, out)["status"] == "STOP_ERROR"


def test_blocked_is_not_empty_history(tmp_path):
    out = tmp_path / "data"
    def blocked():
        raise SourceError("http_error", 1, 403)
    m = run(out, downloader=blocked)
    assert m["state"] == "request_failed"
    assert evaluate(m, out)["status"] == "STOP_ERROR"
