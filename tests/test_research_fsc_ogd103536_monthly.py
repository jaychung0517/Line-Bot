"""No-network checks for one government-licensed FSC historical monthly count CSV."""
from __future__ import annotations
import hashlib
import urllib.error
import pytest

from research_backtest.fsc_ogd103536_monthly_exits import (
    URL, SourceError, download, month_iso, nonnegative_int, parse_csv, run,
)
from research_backtest.fsc_ogd103536_monthly_gate import evaluate

RAW = ("""公告日期,年月,初次上櫃家次,終止上櫃家次,現金增資家次
114/02/20,11401,2,0,1
114/03/20,11402,1,3,1
113/12/20,11312,4,1,0
""").encode("utf-8-sig")


class Response:
    def __init__(self, data=RAW, url=URL):
        self.data, self.url = data, url
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, n): return self.data[:n]
    def geturl(self): return self.url


@pytest.mark.parametrize("source,iso", [
    ("11401", "2025-01"), ("11312", "2024-12"),
    ("202501", "2025-01"), ("2025/01", "2025-01"),
    ("114年1月", "2025-01"), ("2025-01", "2025-01"),
    ("2025/01/30", "2025-01")
])
def test_roc_gregorian_month_formats(source, iso):
    assert month_iso(source) == iso


@pytest.mark.parametrize("source", ["", "2025", "n/a", "11513", "00001", "99999"])
def test_unknown_or_impossible_month_refused(source):
    with pytest.raises(ValueError):
        month_iso(source)


def test_zero_monthly_delisting_is_real_count_not_missing_data():
    assert nonnegative_int("0") == 0
    assert nonnegative_int("1,234") == 1234
    with pytest.raises(ValueError):
        nonnegative_int("")
    with pytest.raises(ValueError):
        nonnegative_int("-")
    with pytest.raises(ValueError):
        nonnegative_int("1.5")


def test_monthly_census_hole_reported_without_zero_filling():
    v = parse_csv(RAW)
    assert v["state"] == "monthly_aggregate_observed"
    assert v["observed_months"] == 3
    assert v["first_month"] == "2024-12"
    assert v["last_month"] == "2025-02"
    assert v["missing_months_in_span"] == 0
    assert v["observed_termination_total"] == 4
    assert v["observed_first_listing_total"] == 7
    assert v["yearly_observed_counts"]["2024"]["terminations"] == 1
    assert v["yearly_observed_counts"]["2025"]["terminations"] == 3
    assert v["company_level_exit_inventory_verified"] is False
    assert v["as_of_publication_time_verified"] is False
    assert v["historical_universe_verified"] is False


def test_missing_intermediate_month_does_not_create_zero_terminations():
    data = RAW.decode("utf-8-sig").replace(
        "114/02/20,11401,2,0,1\n", "")
    m = parse_csv(data.encode())
    assert m["missing_months_in_span"] == 1
    assert m["observed_termination_total"] == 4
    assert len(m["rows"]) == 2


def test_duplicate_revision_month_quarantined():
    text = RAW.decode("utf-8-sig") + "114/09/30,11402,1,5,3\n"
    with pytest.raises(ValueError, match="Duplicate"):
        parse_csv(text.encode("utf-8"))


def test_missing_required_headers_or_html_waf_is_not_zero_exit_history():
    for data in (b"", b"<html>Blocked</html>",
                 "年月,其他增資家次\n11401,1\n".encode()):
        with pytest.raises(ValueError):
            parse_csv(data)


def test_cp950_input_handled_explicitly_without_replacement_chars():
    data = RAW.decode("utf-8-sig").encode("cp950")
    x = parse_csv(data)
    assert x["encoding"] == "cp950"
    assert x["observed_months"] == 3


def test_pinned_dataset_url_and_single_request():
    calls = []
    def opener(req, timeout):
        calls.append((req.full_url, timeout, req.get_method()))
        return Response()
    raw, tries = download(opener=opener)
    assert raw == RAW and tries == 1
    assert calls == [(URL, 20, "GET")]


def test_522_retry_is_finite_then_success():
    attempts, delays = [], []
    def opener(req, timeout):
        attempts.append(True)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "transient", {}, None)
        return Response()
    result, tries = download(opener=opener, sleep=delays.append, jitter=lambda: 0)
    assert tries == 2 and result == RAW and delays == [2]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 525, 526])
def test_4xx_access_or_tls_denial_stops_immediately(status):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, status, "denied", {}, None)
    with pytest.raises(SourceError) as exc:
        download(opener=opener, sleep=lambda _: pytest.fail("Denied not retryable"))
    assert exc.value.status == status and exc.value.attempts == 1
    assert len(calls) == 1


def test_redirect_to_new_host_rejected():
    with pytest.raises(SourceError) as exc:
        download(opener=lambda *_a, **_kw: Response(url="https://example.org/"))
    assert exc.value.reason == "unapproved_redirect"


def test_sha256_reparse_and_independent_stop_gate(tmp_path):
    folder = tmp_path / "fsc"
    m = run(folder, downloader=lambda: (RAW, 1))
    assert m["state"] == "monthly_aggregate_observed"
    assert m["raw_sha256"] == hashlib.sha256(RAW).hexdigest()
    status = evaluate(m, folder)
    assert status["status"] == "STOP_REVIEW_REQUIRED"
    assert status["errors"] == []
    assert status["observed_months"] == 3
    assert status["next_stage_started"] is False


def test_original_or_normalized_source_tamper_must_stop(tmp_path):
    folder = tmp_path / "fsc"
    m = run(folder, downloader=lambda: (RAW, 1))
    (folder / "normalized_monthly_exit_counts.csv").write_text("fake")
    assert evaluate(m, folder)["status"] == "STOP_ERROR"
    (folder / "normalized_monthly_exit_counts.csv").unlink()
    assert evaluate(m, folder)["status"] == "STOP_ERROR"


def test_unsupported_pit_and_company_exit_coverage_claim_blocked(tmp_path):
    folder = tmp_path / "fsc"
    m = run(folder, downloader=lambda: (RAW, 1))
    m["company_level_exit_inventory_verified"] = True
    assert evaluate(m, folder)["status"] == "STOP_ERROR"
    m["company_level_exit_inventory_verified"] = False
    m["historical_universe_verified"] = True
    assert evaluate(m, folder)["status"] == "STOP_ERROR"


def test_http_403_not_mistaken_for_no_historical_exits(tmp_path):
    folder = tmp_path / "fsc"
    def blocked():
        raise SourceError("http_error", 1, 403)
    m = run(folder, downloader=blocked)
    assert m["state"] == "request_failed" and m["http_status"] == 403
    assert (folder / "manifest.json").is_file()
    assert evaluate(m, folder)["status"] == "STOP_ERROR"


# The exact *formats* observed in official first-run #43137412224;
# unlike our original synthetic data, there are only 2 months, a blank
# terminated count and an integer-looking "1.0" entry.
ACTUAL_SOURCE_FORMAT = ("""公告日期,初次上櫃家次,年月,終止上櫃家次
20260617,3,202604,
20260617,5,202605,1.0
""").encode("utf-8-sig")


def test_real_official_two_month_null_count_never_becomes_zero(tmp_path):
    data = parse_csv(ACTUAL_SOURCE_FORMAT)
    assert data["state"] == "monthly_aggregate_observed"
    assert data["observed_months"] == 2
    assert data["first_month"] == "2026-04"
    assert data["last_month"] == "2026-05"
    assert data["missing_months_in_span"] == 0
    assert data["missing_termination_count_months"] == 1
    assert data["known_termination_count_months"] == 1
    assert data["rows"] == [
        {"month": "2026-04", "first_listed_count": 3, "terminated_count": None},
        {"month": "2026-05", "first_listed_count": 5, "terminated_count": 1},
    ]
    assert data["observed_termination_total"] == 1  # only 1 known month
    assert data["observed_first_listing_total"] == 8
    assert data["company_level_exit_inventory_verified"] is False
    folder = tmp_path / "actual-fsc"
    m = run(folder, downloader=lambda: (ACTUAL_SOURCE_FORMAT, 1))
    assert m["state"] == "monthly_aggregate_observed"
    verdict = evaluate(m, folder)
    assert verdict["status"] == "STOP_REVIEW_REQUIRED"
    assert verdict["errors"] == []
    assert any("UNKNOWN, not zero" in t for t in verdict["pending"])
    assert any("Fewer than 12" in t for t in verdict["pending"])


def test_integer_looking_decimal_only_without_truncating_fraction():
    assert nonnegative_int("1.0") == 1
    assert nonnegative_int("12.000") == 12
    assert nonnegative_int("0.0") == 0
    for bad in ("1.50", "-1.0", "nan", "", "--"):
        with pytest.raises(ValueError):
            nonnegative_int(bad)


def test_unknown_count_and_missing_month_are_distinct(tmp_path):
    data = ("""年月,初次上櫃家次,終止上櫃家次
202601,2,
202603,0,0
""").encode()
    info = parse_csv(data)
    assert info["missing_months_in_span"] == 1
    assert info["missing_termination_count_months"] == 1
    assert info["known_termination_count_months"] == 1
    assert info["observed_termination_total"] == 0
    assert info["observed_months"] == 2
    folder = tmp_path / "partial"
    report = run(folder, downloader=lambda: (data, 1))
    assert evaluate(report, folder)["status"] == "STOP_REVIEW_REQUIRED"


def test_fsc_current_year_only_does_not_prove_2006_to_2026():
    data = parse_csv(ACTUAL_SOURCE_FORMAT)
    assert set(data["yearly_observed_counts"]) == {"2026"}
    assert data["yearly_observed_counts"]["2026"]["observed_months"] == 2
    assert data["yearly_observed_counts"]["2026"]["known_termination_count_months"] == 1
    assert data["full_historical_months_verified"] is False
