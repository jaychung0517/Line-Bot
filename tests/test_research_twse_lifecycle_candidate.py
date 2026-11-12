"""Research-only offline artifact replay: separate lifecycle and code identity."""
import hashlib
import json
import pytest

from research_backtest.twse_ogd11542_listings import run as listing_run
from research_backtest.twse_delisted_probe import run as delist_run
from research_backtest.twse_lifecycle_candidate_replay import (
    compare, run, verify, LIST_SHA, DELIST_SHA)

LIST = ("公司代號,公司簡稱,股票上市買賣日期,備註\n"
        "2432,新公司,112/05/31,\n"
        "8199,廣鎵,100/09/08,\n"
        "1234,上櫃轉上市,,櫃轉市\n").encode("utf-8")
DELIST = ("""<html><table><tr><th>終止上市日期</th><th>公司名稱</th><th>上市編號</th></tr>
<tr><td>097年09月01日</td><td>舊公司</td><td>2432</td></tr>
<tr><td>101年12月28日</td><td>廣鎵</td><td>8199</td></tr>
</table></html>""").encode("utf-8")


def input_sources(tmp_path):
    d1, d2 = tmp_path / "listing", tmp_path / "delist"
    listing_run(d1, downloader=lambda: (LIST, 1))
    delist_run(d2, downloader=lambda: (DELIST, 1))
    return d1, d2, {"list_sha": hashlib.sha256(LIST).hexdigest(),
                    "delist_sha": hashlib.sha256(DELIST).hexdigest()}


def test_code_reuse_does_not_make_a_valid_interval(tmp_path):
    d1, d2, pins = input_sources(tmp_path)
    m, pairs, transfers = compare(d1, d2, **pins)
    assert m["matched_code_pairs"] == 2
    assert m["overlap_date_classes"] == {
        "SOURCE_START_AFTER_EXIT": 1, "SOURCE_START_NOT_AFTER_EXIT": 1,
    }
    assert m["dated_pair_exact_names"] == 1
    assert m["dated_pair_name_mismatch"] == 1
    assert pairs[0]["code"] == "2432"
    assert pairs[0]["issuer_identity_verified"] is False
    assert m["total_otc_transfer_note_leads"] == 1
    assert m["otc_transfer_note_leads_without_listing_date"] == 1
    assert transfers[0]["transfer_date_verified"] is False


def test_derived_files_exact_source_replay(tmp_path):
    d1, d2, pins = input_sources(tmp_path)
    out = tmp_path / "result"
    manifest = run(d1, d2, out, **pins)
    assert manifest["state"] == "TWO_OFFICIAL_EX_POST_SOURCES_UNVERIFIED_IDENTITY"
    assert verify(d1, d2, out, **pins)["status"] == "STOP_REVIEW_REQUIRED"
    assert not verify(d1, d2, out, **pins)["errors"]
    assert manifest["full_market_backtest_enabled"] is False


def test_source_hash_must_equal_pinned_original(tmp_path):
    d1, d2, _ = input_sources(tmp_path)
    m = run(d1, d2, tmp_path / "result",
            list_sha=LIST_SHA, delist_sha=DELIST_SHA)
    assert m["state"] == "STOP_ERROR"
    assert "SHA256" in m["error"]


def test_tampered_derived_or_fabricated_identity_rejected(tmp_path):
    d1, d2, pins = input_sources(tmp_path)
    out = tmp_path / "result"
    m = run(d1, d2, out, **pins)
    m["issuer_identity_verified"] = True
    (out / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    assert verify(d1, d2, out, **pins)["status"] == "STOP_ERROR"
    m["issuer_identity_verified"] = False
    (out / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    (out / "code_overlap_candidates.csv").write_bytes(b"forged")
    assert verify(d1, d2, out, **pins)["status"] == "STOP_ERROR"


def test_tampered_prior_listing_original_is_blocked(tmp_path):
    d1, d2, pins = input_sources(tmp_path)
    out = tmp_path / "result"
    run(d1, d2, out, **pins)
    (d1 / "original.csv").write_bytes(b"modified")
    assert verify(d1, d2, out, **pins)["status"] == "STOP_ERROR"


def test_new_listing_date_not_from_application_date(tmp_path):
    d1, d2, pins = input_sources(tmp_path)
    m, _, transfers = compare(d1, d2, **pins)
    assert transfers[0]["reported_listing_date"] is None
    assert m["source_notes_are_not_verified_transfer_effective_dates"] is True
