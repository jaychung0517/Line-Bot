"""No-network OGD #48665 historical halt announcement evidence tests."""
from __future__ import annotations
import hashlib
import urllib.error

import pytest
from research_backtest.tpex_ogd_halt_history import (
    URL, SourceError, download, parse_csv, date_iso, source_year, run,
)
from research_backtest.tpex_ogd_halt_gate import evaluate

CSV_DATA = ("""資料日期,編號,證券代號,證券名稱,暫停交易日期,暫停交易時間,恢復交易日期,恢復交易時間
115/11/12,1,8069,模擬公司一,115/11/13,09:00,115/11/16,09:00
104/06/01,2,6488,模擬公司二,104/06/02,09:00,,
""").encode("utf-8-sig")


class Response:
    def __init__(self, raw=CSV_DATA, final=URL):
        self.raw, self.final = raw, final
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def geturl(self): return self.final
    def read(self, n): return self.raw[:n]


def test_roc_and_gregorian_dates():
    assert date_iso("115/11/13") == "2026-11-13"
    assert date_iso("104-06-02") == "2015-06-02"
    assert date_iso("2026/11/13") == "2026-11-13"
    assert date_iso("114年01月01日") == "2025-01-01"
    assert date_iso("") == ""
    with pytest.raises(ValueError):
        date_iso("not-a-date")


def test_source_rows_are_announcements_not_guaranteed_trading_halts():
    data = parse_csv(CSV_DATA)
    assert data["state"] == "announcement_rows_observed"
    assert data["row_count"] == 2
    assert data["source_year_counts"] == {"2026": 1, "2015": 1}
    assert data["missing_resume_dates"] == 1
    assert data["rows"][0]["halt_date_observed"] == "2026-11-13"
    assert data["rows"][1]["resume_date_observed"] == ""
    assert data["historical_nontradability_census_verified"] is False
    assert data["point_in_time_verified"] is False


def test_legacy_big5_source_is_decoded_explicitly():
    legacy = CSV_DATA.decode("utf-8-sig").encode("cp950")
    result = parse_csv(legacy)
    assert result["encoding"] == "cp950"
    assert result["row_count"] == 2


def test_missing_csv_headers_or_html_blocked():
    for raw in (b"", b"<html>blocked</html>", b"not,official,columns\n1,2,3"):
        with pytest.raises(ValueError):
            parse_csv(raw)


def test_fixed_portal_listed_url_with_bounded_timeout():
    calls = []
    def opener(req, timeout):
        calls.append((req.full_url, timeout))
        return Response()
    raw, attempts = download(opener=opener)
    assert raw == CSV_DATA and attempts == 1 and calls == [(URL, 20)]


def test_522_retry_one_transient_error_then_success():
    sleeps, calls = [], []
    def opener(req, timeout):
        calls.append(True)
        if len(calls) == 1:
            raise urllib.error.HTTPError(URL, 522, "gateway", {}, None)
        return Response()
    raw, attempts = download(opener=opener, sleeper=sleeps.append, jitter=lambda: 0)
    assert raw == CSV_DATA and attempts == 2 and sleeps == [2]


@pytest.mark.parametrize("http_status", [400, 401, 403, 404, 525])
def test_nonretryable_errors_stop_on_first_request(http_status):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(URL, http_status, "denied", {}, None)
    with pytest.raises(SourceError) as e:
        download(opener=opener, sleeper=lambda _: pytest.fail("No retry allowed"))
    assert e.value.status == http_status and e.value.attempts == 1
    assert len(calls) == 1


def test_redirect_is_not_followed_or_trusted():
    with pytest.raises(SourceError) as e:
        download(opener=lambda req, timeout: Response(final="https://unknown.example/file"))
    assert e.value.reason == "unapproved_redirect"


def test_network_retry_exhaustion_is_preserved(tmp_path):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.URLError("connection refused")
    with pytest.raises(SourceError) as e:
        download(opener=opener, sleeper=lambda _: None, jitter=lambda: 0, max_attempts=3)
    assert e.value.reason == "network_retries_exhausted"
    assert e.value.attempts == len(calls) == 3


def test_official_raw_csv_normalized_sha256_and_review_gate(tmp_path):
    root = tmp_path / "suspensions"
    r = run(root, downloader=lambda: (CSV_DATA, 1))
    assert r["state"] == "announcement_rows_observed"
    assert r["raw_sha256"] == hashlib.sha256(CSV_DATA).hexdigest()
    decision = evaluate(r, root)
    assert decision["status"] == "STOP_REVIEW_REQUIRED"
    assert decision["errors"] == []
    assert decision["rows_observed"] == 2
    assert not decision["daily_tradability_verified"]


def test_raw_source_or_normalized_csv_tamper_stops(tmp_path):
    root = tmp_path / "suspensions"
    r = run(root, downloader=lambda: (CSV_DATA, 1))
    (root / "normalized_halt_announcements.csv").write_text("fake", encoding="utf-8")
    assert evaluate(r, root)["status"] == "STOP_ERROR"
    (root / "normalized_halt_announcements.csv").unlink()
    assert evaluate(r, root)["status"] == "STOP_ERROR"


def test_fabricated_pit_or_suspension_completeness_is_rejected(tmp_path):
    root = tmp_path / "suspensions"
    r = run(root, downloader=lambda: (CSV_DATA, 1))
    r["point_in_time_verified"] = True
    assert evaluate(r, root)["status"] == "STOP_ERROR"
    r["point_in_time_verified"] = False
    r["historical_nontradability_census_verified"] = True
    assert evaluate(r, root)["status"] == "STOP_ERROR"


def test_403_source_failure_keeps_manifest_and_not_zero_halts(tmp_path):
    root = tmp_path / "suspensions"
    def downloader():
        raise SourceError("http_error", 1, 403)
    r = run(root, downloader=downloader)
    assert r["state"] == "request_failed" and r["http_status"] == 403
    assert (root / "manifest.json").exists()
    assert evaluate(r, root)["status"] == "STOP_ERROR"


# Literal *format* excerpts from official 2026 source: record-year 115 is not
# a publication date; security codes can include bonds/warrants or U suffixes.
ACTUAL_FORMAT = ("""資料日期,編號,證券代號,證券名稱,暫停交易日期,暫停交易時間,恢復交易日期,恢復交易時間
"115","1","1788","杏昌","1150618","080000","",""
"115","2","1788","杏昌","","","1150622","080000"
"115","3","19094","榮成四","1150812","080000","",""
"115","4","72597U","合成格式測試","1150731","080000","",""
""").encode("utf-8")


def test_real_roc_compact_dates_and_year_only_are_not_pit_timestamps():
    assert date_iso("1150618") == "2026-06-18"
    assert date_iso("1150622") == "2026-06-22"
    assert date_iso("990101") == "2010-01-01"
    assert date_iso("20261113") == "2026-11-13"
    assert source_year("115") == ("2026", "", True)
    with pytest.raises(ValueError):
        date_iso("115")  # 2026 observed year, not a known-at date


def test_real_source_format_counts_non_equity_rows_without_discarding_them(tmp_path):
    d = parse_csv(ACTUAL_FORMAT)
    assert d["state"] == "announcement_rows_observed"
    assert d["row_count"] == 4
    assert d["source_year_counts"] == {"2026": 4}
    assert d["year_only_source_date_rows"] == 4
    assert d["invalid_dates"] == 0
    assert d["invalid_codes"] == 0
    assert d["non_four_digit_code_rows"] == 2
    assert d["four_digit_distinct_code_count"] == 1
    assert d["alphanumeric_code_rows"] == 1
    assert d["halt_only_rows"] == 3 and d["resume_only_rows"] == 1
    assert d["rows"][0]["announcement_date_observed"] == ""
    assert d["rows"][0]["halt_date_observed"] == "2026-06-18"
    assert all(r["ordinary_equity_type_verified"] == "False" for r in d["rows"])
    folder = tmp_path / "actual-format"
    m = run(folder, downloader=lambda: (ACTUAL_FORMAT, 1))
    assert evaluate(m, folder)["status"] == "STOP_REVIEW_REQUIRED"
    assert evaluate(m, folder)["errors"] == []


def test_unknown_source_year_or_date_is_not_an_approved_evidence_row(tmp_path):
    corrupted = ACTUAL_FORMAT.replace(b'"1150618"', b'"not-date"', 1)
    target = tmp_path / "bad-year"
    m = run(target, downloader=lambda: (corrupted, 1))
    assert m["invalid_dates"] == 1
    assert evaluate(m, target)["status"] == "STOP_ERROR"


def test_alphanumeric_codes_are_not_ordinary_equity_without_independent_evidence():
    data = parse_csv(ACTUAL_FORMAT)
    assert data["rows"][-1]["code"] == "72597U"
    assert data["non_four_digit_code_rows"] == 2
    assert not data["ordinary_equity_classification_verified"]
