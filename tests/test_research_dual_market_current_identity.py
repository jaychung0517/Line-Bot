"""Synthetic fixture for dual *current* company snapshots; no live market data."""
from __future__ import annotations

import json

from research_backtest.tpex_ogd_issuer_snapshot import run as run_tpex
from research_backtest.twse_ogd_issuer_snapshot import run as run_twse
from research_backtest.dual_market_current_identity import compare, run
from research_backtest.dual_market_current_identity_gate import evaluate


def fake_source(market, entries):
    date_field = "上市日期" if market == "TWSE" else "上櫃日期"
    rows = ["出表日期,公司代號,公司名稱,營利事業統一編號," + date_field]
    for code, company, rid in entries:
        rows.append("115/11/12," + code + "," + company + "," + rid + ",114/01/01")
    return ("\n".join(rows) + "\n").encode("utf-8-sig")


def fixtures(tmp_path, twse=None, tpex=None):
    twse = twse if twse is not None else [
        ("2330", "上市甲", "11111111"), ("2317", "上市乙", "22222222"),
        ("9999", "上市丙", "33333333")]
    tpex = tpex if tpex is not None else [
        ("2330", "上櫃丁", "44444444"), ("8069", "上櫃戊", "11111111"),
        ("7777", "上櫃己", "33333333")]
    twse_dir = tmp_path / "twse"
    tpex_dir = tmp_path / "tpex"
    m1 = run_twse(twse_dir, downloader=lambda: (fake_source("TWSE", twse), 1))
    m2 = run_tpex(tpex_dir, downloader=lambda: (fake_source("TPEX", tpex), 1))
    assert m1["state"] == m2["state"] == "issuer_snapshot_observed"
    return twse_dir, tpex_dir


def test_current_cross_market_collision_candidates_are_not_transfers(tmp_path):
    l, o = fixtures(tmp_path)
    result = compare(l, o)
    assert result["counts"]["current_twse"] == 3
    assert result["counts"]["current_tpex"] == 3
    assert result["counts"]["combined_market_code_rows"] == 6
    assert result["counts"]["twse_missing_registration_id"] == 0
    assert result["counts"]["tpex_missing_registration_id"] == 0
    assert result["counts"]["same_code_pairs"] == 1
    assert result["counts"]["same_registration_id_keys"] == 2
    assert result["counts"]["review_candidate_pairs"] == 3
    assert result["counts"]["candidate_classes"] == {
        "CODE_MATCH_REGISTRATION_DIFFERS": 1,
        "REGISTRATION_MATCH_CODE_DIFFERS": 2,
    }
    assert result["historical_universe_verified"] is False
    assert result["point_in_time_verified"] is False
    assert result["market_transfers_verified"] is False
    assert all(r["same_issuer_verified"] == "False" for r in result["candidates"])


def test_source_hashes_and_normalized_candidate_report_are_independent(tmp_path):
    l, o = fixtures(tmp_path)
    target = tmp_path / "results"
    data = run(l, o, target)
    assert data["status"] == "CURRENT_SNAPSHOT_REVIEW_ONLY"
    verdict = evaluate(data, l, o, target)
    assert verdict["status"] == "STOP_REVIEW_REQUIRED"
    assert verdict["errors"] == []
    assert verdict["review_candidate_pairs"] == 3
    assert verdict["next_stage_started"] is False


def test_corruption_of_original_twse_file_blocks_automated_join(tmp_path):
    l, o = fixtures(tmp_path)
    (l / "source_current_twse_issuers.csv").write_text("tampered")
    assert run(l, o, tmp_path / "results")["status"] == "STOP_ERROR"


def test_corruption_of_original_tpex_file_blocks_automated_join(tmp_path):
    l, o = fixtures(tmp_path)
    (o / "source_current_tpex_issuers.csv").write_text("tampered")
    assert run(l, o, tmp_path / "results")["status"] == "STOP_ERROR"


def test_candidate_output_tamper_detected(tmp_path):
    l, o = fixtures(tmp_path)
    target = tmp_path / "results"
    m = run(l, o, target)
    (target / "review_candidates.csv").write_text("wrong")
    assert evaluate(m, l, o, target)["status"] == "STOP_ERROR"


def test_pit_and_historical_fabrication_rejected(tmp_path):
    l, o = fixtures(tmp_path)
    target = tmp_path / "results"
    report = run(l, o, target)
    report["historical_universe_verified"] = True
    assert evaluate(report, l, o, target)["status"] == "STOP_ERROR"


def test_same_registration_id_repeated_within_market_is_ambiguous(tmp_path):
    l, o = fixtures(tmp_path, twse=[
        ("2330", "甲", "11111111"), ("2317", "乙", "11111111")],
        tpex=[("8069", "丙", "11111111")])
    result = compare(l, o)
    assert result["counts"]["ambiguous_registration_ids_within_market"][
        "twse_registration_ids_with_multiple_codes"] == 1
    assert result["counts"]["review_candidate_pairs"] == 2
    assert result["same_issuer_verified"] is False


def test_zero_current_overlap_is_not_zero_historical_transfer_evidence(tmp_path):
    l, o = fixtures(tmp_path, twse=[("2330", "甲", "11111111")],
                    tpex=[("8069", "乙", "22222222")])
    target = tmp_path / "results"
    report = run(l, o, target)
    assert report["counts"]["review_candidate_pairs"] == 0
    assert report["counts"]["same_code_pairs"] == 0
    assert report["historical_universe_verified"] is False
    assert evaluate(report, l, o, target)["status"] == "STOP_REVIEW_REQUIRED"


def test_bad_source_license_blocks_pairing(tmp_path):
    l, o = fixtures(tmp_path)
    manifest_path = l / "manifest.json"
    meta = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta["license_from_dataset_metadata"] = "UNKNOWN"
    manifest_path.write_text(json.dumps(meta), encoding="utf-8")
    assert run(l, o, tmp_path / "results")["status"] == "STOP_ERROR"


def test_missing_official_source_artifact_is_error_not_zero_members(tmp_path):
    l, o = fixtures(tmp_path)
    (o / "manifest.json").unlink()
    assert run(l, o, tmp_path / "results")["status"] == "STOP_ERROR"


def test_zero_registration_placeholders_do_not_match_across_markets(tmp_path):
    l, o = fixtures(tmp_path, twse=[
        ("9103", "合成上市外國證券", "00000000"),
        ("2330", "合成上市本國證券", "11111111")],
        tpex=[("8069", "合成上櫃外國證券", "00000000")])
    data = compare(l, o)
    assert data["counts"]["twse_missing_registration_id"] == 1
    assert data["counts"]["tpex_missing_registration_id"] == 1
    assert data["counts"]["same_registration_id_keys"] == 0
    assert data["counts"]["review_candidate_pairs"] == 0
    assert data["counts"]["ambiguous_registration_ids_within_market"][
        "twse_registration_ids_with_multiple_codes"] == 0
    assert data["historical_universe_verified"] is False


def test_stale_normalized_zero_registration_artifact_fails_source_replay(tmp_path):
    l, o = fixtures(tmp_path, twse=[
        ("9103", "合成上市外國證券", "00000000")],
        tpex=[("8069", "合成上櫃證券", "11111111")])
    file = l / "normalized_current_issuers.csv"
    old = file.read_text(encoding="utf-8")
    # Simulate the old normalizer that incorrectly left the zero placeholder
    # as a valid registration ID. Even after refreshing the recorded digest,
    # independent raw-source re-normalization MUST catch the mismatch.
    corrupted = old.replace(",9103,合成上市外國證券,,", ",9103,合成上市外國證券,00000000,")
    assert corrupted != old
    file.write_text(corrupted, encoding="utf-8")
    mpath = l / "manifest.json"
    meta = json.loads(mpath.read_text(encoding="utf-8"))
    import hashlib
    meta["normalized_sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
    meta["normalized_bytes"] = file.stat().st_size
    mpath.write_text(json.dumps(meta), encoding="utf-8")
    assert run(l, o, tmp_path / "out")["status"] == "STOP_ERROR"
