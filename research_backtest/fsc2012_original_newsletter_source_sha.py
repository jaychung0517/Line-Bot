"""One narrowly scoped FIRST-PARTY FSC original Feb-2012 newsletter proof.

Research-only. One HTTPS GET of exactly the FSC PDF, no TWSE/TPEx/FinMind
market API, no venue-day certification, no orders, prices, returns or profit.
SFB grants accurate NONCOMMERCIAL reproduction of its newsletter, subject to
third-party rights (see PDF copyright notice). Keep original owner-private.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

PDF_URL = (
    "https://www.fsc.gov.tw/fckdowndoc?"
    "file=%2FNewsletter_92_from_SFB_of_FSC%2C_TAIWAN%28_R_O_C_%29.pdf&flag=doc"
)
SCHEMA = "FSC_2012_NEWSLETTER92_ONE_ORIGINAL_PDF_SHA_SOURCE_TIER_V1"
PDF_NAME = "private_original_FSC_Newsletter92_Feb2012.pdf"
MAX_SOURCE_BYTES = 4_000_000
MIN_SOURCE_BYTES = 20_000


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canon(data: dict) -> bytes:
    return (json.dumps(data, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False) + "\n").encode("utf-8")


def is_exact_allowed_url(url: str) -> bool:
    """Never allow redirected domains, query edits, other years or protocols."""
    parts = urllib.parse.urlsplit(url)
    canonical = urllib.parse.urlsplit(PDF_URL)
    return (
        parts.scheme == "https"
        and parts.netloc == canonical.netloc
        and parts.path == canonical.path
        and parts.query == canonical.query
        and not parts.fragment
        and parts.username is None
        and parts.password is None
        and url == PDF_URL
    )


def get_single_original(opener=None) -> bytes:
    if not is_exact_allowed_url(PDF_URL):
        raise ValueError("FSC newsletter immutable source allowlist invalid")
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(
        PDF_URL,
        headers={"User-Agent": "TW-Volume-Noncommercial-Original-Document-Provenance/1.0",
                 "Accept": "application/pdf"},
        method="GET",
    )
    # One bounded request; never retry bans/captcha/403/429; never follow a
    # redirect to another source, even if urllib has followed it automatically.
    with opener(req, timeout=30) as response:
        final = response.geturl()
        if not is_exact_allowed_url(final):
            raise ValueError("Unapproved FSC PDF redirect")
        status = getattr(response, "status", 200)
        if status != 200:
            raise ValueError("Original FSC PDF HTTP status not 200")
        response_type = str(response.headers.get("Content-Type", "")) if hasattr(response, "headers") else "UNKNOWN"
        blob = response.read(MAX_SOURCE_BYTES + 1)
    # Diagnostics only: do not log body excerpts, cookies, headers, or source content.
    if len(blob) < MIN_SOURCE_BYTES or len(blob) > MAX_SOURCE_BYTES:
        raise ValueError(
            f"Original FSC PDF abnormal byte count: size={len(blob)} "
            f"pdf_signature={blob.startswith(b'%PDF-')} "
            f"content_type_is_pdf={'application/pdf' in response_type.lower()}"
        )
    if not blob.startswith(b"%PDF-"):
        raise ValueError(
            f"Official FSC source is not PDF: size={len(blob)} "
            f"content_type_is_pdf={'application/pdf' in response_type.lower()}"
        )
    return blob


def normalize(s: str) -> str:
    return " ".join(s.split())


def analyze(blob: bytes) -> tuple[dict, dict]:
    if len(blob) < MIN_SOURCE_BYTES or len(blob) > MAX_SOURCE_BYTES or not blob.startswith(b"%PDF-"):
        raise ValueError("Original PDF bytes/scope invalid")
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(blob), strict=False)
    if len(reader.pages) != 22:
        raise ValueError("Expected first-party Newsletter 92 exactly 22 PDF pages")
    english_pages = []
    for i in range(13):
        page = reader.pages[i]
        if len(page.get_contents().get_data()) > 8_000_000:
            raise ValueError("Page too large")
        english_pages.append(normalize(page.extract_text() or ""))
    first = english_pages[0]
    if not ("Newsletter" in first and re.search(r"\b92\b", first)
            and re.search(r"\b2012\b", first)):
        raise ValueError("FSC issuer/edition/year not confirmed from original PDF")
    date_page = None
    for i, text in enumerate(english_pages):
        if (
            re.search(r"February\s+4", text, re.I)
            and re.search(r"Saturday", text, re.I)
            and re.search(r"Adjusts\s+to\s+work", text, re.I)
            and re.search(r"March\s+3", text, re.I)
        ):
            date_page = i + 1
            break
    if date_page is None:
        raise ValueError("Original document does not contain 2012 Feb04 WORKDAY calendar")
    rights_page = None
    for i, text in enumerate(english_pages):
        if ("Copyright Notice" in text and "non-" in text
                and "commercial" in text and "third party" in text.lower()):
            rights_page = i + 1
            break
    if rights_page is None:
        raise ValueError("Original newsletter noncommercial-only rights not established")
    summary = {
        "schema": SCHEMA,
        "source_url": PDF_URL,
        "source_publisher": "Financial Supervisory Commission Securities and Futures Bureau, Taiwan",
        "original_immutable_pdf_sha256": sha(blob),
        "original_pdf_bytes": len(blob),
        "pdf_page_count": len(reader.pages),
        "english_official_calendar_pdf_page_number": date_page,
        "english_original_noncommercial_rights_pdf_page_number": rights_page,
        "dated_saturday": "2012-02-04",
        "original_fsc_2012_market_makeup_workday_proved": True,
        "source_exact_unmodified_private_pdf_archived": True,
        "original_pdf_retrieval_not_historic_publication_timestamp": True,
        "fsc_monthly_newsletter_not_pit_pre_2012_02_04_announcement": True,
        "actual_twse_market_executed_trade_original_dataset_verified": False,
        "actual_tpex_market_executed_trade_original_dataset_verified": False,
        "past_security_issuer_pit_legality_and_order_fill_verified": False,
        "all_23_disputed_saturdays_venue_verified": False,
        "licensed_full_market_2006_2025_historical_data_verified": False,
        "complete_corporate_actions_and_adjusted_net_pnl_verified": False,
        "noncommercial_private_archiving_only_third_party_rights_not_granted": True,
        "no_TWSE_TPEX_FinMind_market_requests": True,
    }
    gate = {
        "status": "STOP_REVIEW_REQUIRED",
        "first_party_pdf_original_bytes_and_sha_admitted_only_for_workday_evidence": True,
        "first_party_original_venue_trading_tape_not_admitted": True,
        "not_pit_timestamp_certified": True,
        "no_full_historical_calendar_or_real_trade_profit": True,
    }
    return summary, gate


def output_files(blob: bytes) -> dict[str, bytes]:
    manifest, gate = analyze(blob)
    return {
        PDF_NAME: blob,
        "manifest.json": canon(manifest),
        "quality_gate.json": canon(gate),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    a = parser.parse_args()
    if a.verify:
        original = a.out / PDF_NAME
        if original.is_symlink() or not original.is_file():
            raise ValueError("Private original PDF unavailable for independent replay")
        outputs = output_files(original.read_bytes())
        for name, contents in outputs.items():
            path = a.out / name
            if path.is_symlink() or not path.is_file() or path.read_bytes() != contents:
                raise ValueError("Original FSC document-derived output byte mismatch: " + name)
    else:
        outputs = output_files(get_single_original())
        a.out.mkdir(parents=True, exist_ok=False)
        for name, contents in outputs.items():
            (a.out / name).write_bytes(contents)
    m = json.loads(outputs["manifest.json"])
    print(json.dumps({
        "source_sha256": m["original_immutable_pdf_sha256"],
        "source_bytes": m["original_pdf_bytes"],
        "calendar_page": m["english_official_calendar_pdf_page_number"],
        "document_rights_page": m["english_original_noncommercial_rights_pdf_page_number"],
        "official_workday_discovery_proven": True,
        "real_TWSE_TPEx_execution_verified": False,
        "PIT_at_event_T_verified": False,
        "status": "STOP_REVIEW_REQUIRED",
        "independent_replay_verified": a.verify,
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
