"""Offline OGD-licensed TWSE current issuer snapshot/identity/rights tests."""
from __future__ import annotations

import hashlib
import urllib.error

import pytest

from research_backtest.twse_ogd_issuer_snapshot import (
    URL, ResourceError, download, parse_csv, iso_date, run,
)
from research_backtest.twse_ogd_issuer_gate import evaluate


FIXTURE = ("""出表日期,公司代號,公司名稱,營利事業統一編號,上市日期,董事長
115/11/11,6488,環球晶圓股份有限公司,28112667,104/09/25,無關欄位
115/11/11,8069,元太科技工業股份有限公司,22099890,93/03/30,無關欄位
115/11/11,9999,合成測試公司,,無,無關欄位
""").encode("utf-8-sig")


class Response:
    def __init__(self, data=FIXTURE, final=URL):
        self.data, self.final = data, final
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, n): return self.data[:n]
    def geturl(self): return self.final


def test_roc_listing_dates_are_only_observed_snapshot_fields():
    assert iso_date("104/09/25") == "2015-09-25"
    assert iso_date("93/03/30") == "2004-03-30"
    assert iso_date("2025/11/30") == "2025-11-30"
    assert iso_date("114年01月02日") == "2025-01-02"
    assert iso_date("") is None
    with pytest.raises(ValueError):
        iso_date("bad")


def test_licensed_company_snapshot_normalizes_without_pit_inference():
    out = parse_csv(FIXTURE)
    assert out["state"] == "issuer_snapshot_observed"
    assert out["record_count"] == 3
    assert out["rows"][0]["code"] == "6488"
    assert out["rows"][0]["listed_date_observed"] == "2015-09-25"
    assert out["rows"][1]["code"] == "8069"
    assert out["rows"][1]["listed_date_observed"] == "2004-03-30"
    assert out["missing_registration_id"] == 1
    assert out["missing_or_invalid_listing_date"] == 1
    assert out["invalid_listing_date"] == 1
    assert all(row["point_in_time_verified"] == "False" for row in out["rows"])
    assert out["delisted_company_coverage_verified"] is False


def test_legacy_cp950_decoding_without_silent_replacements():
    converted = FIXTURE.decode("utf-8-sig").encode("cp950")
    out = parse_csv(converted)
    assert out["encoding"] == "cp950"
    assert out["record_count"] == 3


def test_missing_important_headers_are_rejected():
    with pytest.raises(ValueError):
        parse_csv("公司代號,公司名稱\n6488,某公司\n".encode())


def test_html_waf_or_empty_csv_cannot_be_mistaken_for_zero_issuers():
    for raw in (b"", b"<html><body>blocked</body></html>"):
        with pytest.raises(ValueError):
            parse_csv(raw)


def test_duplicate_snapshot_code_rejected_without_merging():
    text = FIXTURE.decode("utf-8-sig")
    text += "115/11/11,6488,不同公司,11111111,111/10/10,測試\n"
    with pytest.raises(ValueError, match="Duplicate"):
        parse_csv(text.encode())


def test_invalid_company_code_not_silently_considered_equity():
    csv = "公司代號,公司名稱,營利事業統一編號,上市日期\n123,其他,12345678,114/01/01\n6488,樣本,12345678,114/01/01\n"
    out = parse_csv(csv.encode())
    assert out["record_count"] == 1
    assert out["invalid_codes_or_names"] == 1


def test_fixed_source_and_twenty_second_timeout():
    calls = []
    def opener(req, timeout):
        calls.append(req.full_url)
        assert timeout == 20
        return Response()
    raw, attempts = download(opener=opener)
    assert attempts == 1 and calls == [URL] and raw == FIXTURE


def test_transient_522_retried_then_success():
    calls, delays = [], []
    def opener(req, timeout):
        calls.append(True)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 522, "origin timeout", {}, None)
        return Response()
    raw, attempts = download(opener=opener, sleeper=delays.append, jitter=lambda: 0)
    assert raw == FIXTURE and attempts == 2 and delays == [2]


@pytest.mark.parametrize("code", [400, 401, 403, 404, 525])
def test_access_denial_or_tls_ambiguity_never_retried(code):
    calls = []
    def opener(req, timeout):
        calls.append(True)
        raise urllib.error.HTTPError(req.full_url, code, "denied", {}, None)
    with pytest.raises(ResourceError) as error:
        download(opener=opener, sleeper=lambda _: pytest.fail("No retry allowed"))
    assert len(calls) == 1 and error.value.code == code and error.value.attempts == 1


def test_unapproved_redirect_never_followed_for_accepted_data():
    with pytest.raises(ResourceError) as error:
        download(opener=lambda req, timeout: Response(final="https://example.com/"))
    assert error.value.kind == "unapproved_redirect"


def test_hashed_raw_and_normalized_csv_still_not_historical_pit(tmp_path):
    folder = tmp_path / "issuer"
    manifest = run(folder, downloader=lambda: (FIXTURE, 1))
    assert manifest["state"] == "issuer_snapshot_observed"
    assert manifest["raw_sha256"] == hashlib.sha256(FIXTURE).hexdigest()
    assert manifest["record_count"] == 3
    verdict = evaluate(manifest, folder)
    assert verdict["status"] == "STOP_REVIEW_REQUIRED"
    assert verdict["errors"] == []
    assert verdict["historical_membership_verified"] is False
    assert verdict["current_issuer_rows_observed"] == 3


def test_tamper_source_or_claim_hist_membership_fails_closed(tmp_path):
    folder = tmp_path / "issuer"
    manifest = run(folder, downloader=lambda: (FIXTURE, 1))
    manifest["historical_membership_verified"] = True
    assert evaluate(manifest, folder)["status"] == "STOP_ERROR"
    manifest["historical_membership_verified"] = False
    (folder / "normalized_current_issuers.csv").write_text("fake")
    assert evaluate(manifest, folder)["status"] == "STOP_ERROR"


def test_live_403_keeps_failure_manifest_and_no_empty_market_claim(tmp_path):
    folder = tmp_path / "issuer"
    def refused():
        raise ResourceError("http_error", 1, 403)
    manifest = run(folder, downloader=refused)
    assert manifest["state"] == "request_failed"
    assert manifest["http_status"] == 403
    assert (folder / "manifest.json").is_file()
    assert evaluate(manifest, folder)["status"] == "STOP_ERROR"


def test_all_zero_registration_id_is_missing_not_a_company_match(tmp_path):
    header = "出表日期,公司代號,公司名稱,營利事業統一編號,上市日期\n"
    raw = (header + "115/11/12,9103,合成外國公司,00000000,114/01/01\n").encode("utf-8-sig")
    parsed = parse_csv(raw)
    assert parsed["record_count"] == 1
    assert parsed["missing_registration_id"] == 1
    assert parsed["rows"][0]["company_registration_id"] == ""
    folder = tmp_path / "placeholder"
    manifest = run(folder, downloader=lambda: (raw, 1))
    assert manifest["state"] == "issuer_snapshot_observed"
    assert manifest["missing_registration_id"] == 1
    assert evaluate(manifest, folder)["status"] == "STOP_REVIEW_REQUIRED"
    assert evaluate(manifest, folder)["errors"] == []
