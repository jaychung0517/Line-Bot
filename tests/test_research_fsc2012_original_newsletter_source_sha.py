"""Network-free source rights, byte cap, identity and misclassification guards."""
import sys
import types

import pytest

from research_backtest import fsc2012_original_newsletter_source_sha as m


class FakeResponse:
    def __init__(self, blob, url=m.PDF_URL, status=200):
        self.blob = blob
        self.url = url
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def geturl(self):
        return self.url

    def read(self, size):
        return self.blob[:size]


def test_only_exact_fsc_document_allowed():
    assert m.is_exact_allowed_url(m.PDF_URL)
    for bad in (
        m.PDF_URL.replace("https:", "http:"),
        m.PDF_URL.replace("www.fsc.gov.tw", "example.com"),
        m.PDF_URL + "&date=20120204",
        m.PDF_URL.replace("Newsletter_92", "Newsletter_93"),
        "https://www.fsc.gov.tw/other",
    ):
        assert not m.is_exact_allowed_url(bad)


def test_fetch_single_request_redirect_and_oversize_fail_closed():
    blob = b"%PDF-1.4" + b"x" * m.MIN_SOURCE_BYTES
    called = []
    def opener(req, timeout):
        called.append((req.full_url, timeout))
        return FakeResponse(blob)
    assert m.get_single_original(opener=opener) == blob
    assert called == [(m.PDF_URL, 30)]
    with pytest.raises(ValueError, match="redirect"):
        m.get_single_original(lambda req, timeout: FakeResponse(blob, "https://evil.example/file.pdf"))
    with pytest.raises(ValueError, match="status"):
        m.get_single_original(lambda req, timeout: FakeResponse(blob, status=403))
    with pytest.raises(ValueError, match="abnormal"):
        m.get_single_original(lambda req, timeout: FakeResponse(b"%PDF-" + b"x" * m.MAX_SOURCE_BYTES))
    with pytest.raises(ValueError, match="not PDF"):
        m.get_single_original(lambda req, timeout: FakeResponse(b"HTML" + b"x" * m.MIN_SOURCE_BYTES))


class FakeContent:
    def get_data(self):
        return b"test"


class FakePage:
    def __init__(self, text):
        self.text = text

    def get_contents(self):
        return FakeContent()

    def extract_text(self):
        return self.text


def fake_reader(monkeypatch, with_workday=True, with_rights=True):
    pages = [FakePage("") for _ in range(22)]
    pages[0] = FakePage("Newsletter No: 92 February, 2012")
    pages[3] = FakePage(
        "2012 Non-weekend days markets closed and make-up days "
        + ("February 4 Saturday Adjusts to work March 3 Saturday Adjusts to work"
           if with_workday else "February 4 Monday No trade March 3 Saturday")
    )
    pages[12] = FakePage(
        "Copyright Notice: Copyright protected materials on this newsletter shall not "
        "be used for commercial purposes. The SFB permits accurate reproduction for "
        "non-commercial use. When third party copyright is involved, permission is required."
        if with_rights else "No source permissions"
    )
    monkeypatch.setitem(sys.modules, "pypdf", types.SimpleNamespace(
        PdfReader=lambda *args, **kwargs: types.SimpleNamespace(pages=pages)
    ))


def test_first_party_only_workday_evidence_never_session_or_profit(monkeypatch):
    fake_reader(monkeypatch)
    blob = b"%PDF-1.4" + b"z" * m.MIN_SOURCE_BYTES
    outputs = m.output_files(blob)
    assert outputs[m.PDF_NAME] == blob
    import json
    manifest = json.loads(outputs["manifest.json"])
    gate = json.loads(outputs["quality_gate.json"])
    assert manifest["original_immutable_pdf_sha256"] == m.sha(blob)
    assert manifest["english_official_calendar_pdf_page_number"] == 4
    assert manifest["english_original_noncommercial_rights_pdf_page_number"] == 13
    assert manifest["actual_twse_market_executed_trade_original_dataset_verified"] is False
    assert manifest["actual_tpex_market_executed_trade_original_dataset_verified"] is False
    assert manifest["fsc_monthly_newsletter_not_pit_pre_2012_02_04_announcement"] is True
    assert gate["status"] == "STOP_REVIEW_REQUIRED"
    assert outputs["manifest.json"] == m.canon(manifest)


def test_missing_real_workday_or_noncommercial_license_fails(monkeypatch):
    blob = b"%PDF-1.4" + b"x" * m.MIN_SOURCE_BYTES
    fake_reader(monkeypatch, with_workday=False)
    with pytest.raises(ValueError, match="WORKDAY"):
        m.analyze(blob)
    fake_reader(monkeypatch, with_rights=False)
    with pytest.raises(ValueError, match="rights"):
        m.analyze(blob)


def test_non_pdf_and_truncated_documents_fail(monkeypatch):
    fake_reader(monkeypatch)
    with pytest.raises(ValueError, match="bytes"):
        m.analyze(b"%PDF-1.4")
    with pytest.raises(ValueError, match="bytes"):
        m.analyze(b"NOT A PDF" + b"x" * m.MIN_SOURCE_BYTES)
