"""Offline deterministic reconciliation of immutable official research evidence.

The fixtures are fake only: no GitHub, websites, tokens, or actual trading data.
"""
from __future__ import annotations

import csv
import hashlib
import json

from research_backtest.retrospective_code_collisions import (
    EvidenceError, reconcile, run, sha256,
)
from research_backtest.retrospective_code_gate import evaluate


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path.read_bytes()


def manifest(folder, data):
    (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")


def sources(tmp_path):
    current = tmp_path / "current"
    twse = tmp_path / "twse"
    tpex = tmp_path / "tpex"
    for p in (current, twse, tpex):
        p.mkdir()

    raw_current = b"licensed CSV original fixture"
    (current / "source_current_tpex_issuers.csv").write_bytes(raw_current)
    current_csv = write_csv(current / "normalized_current_issuers.csv",
        ["market", "code", "company_name", "company_registration_id",
         "listed_date_observed", "snapshot_only", "point_in_time_verified"],
        [["TPEX", "6423", "合成公司甲", "12345678", "2025-01-01", "True", "False"],
         ["TPEX", "6488", "合成公司乙", "12345679", "2020-01-01", "True", "False"],
         ["TPEX", "8069", "合成公司丙", "12345680", "2010-01-01", "True", "False"]])
    manifest(current, {
        "schema_version": 1, "scope": "one_licensed_current_tpex_company_csv",
        "portal_dataset_id": "25036", "license_from_dataset_metadata": "OGDL-Taiwan-1.0",
        "state": "issuer_snapshot_observed", "point_in_time_verified": False,
        "historical_membership_verified": False, "raw_sha256": sha256(raw_current),
        "raw_bytes": len(raw_current), "normalized_sha256": sha256(current_csv),
        "normalized_bytes": len(current_csv), "record_count": 3,
    })

    twse_raw = b"<html>synthetic termination source</html>"
    (twse / "raw_twse_delist.html").write_bytes(twse_raw)
    twse_csv = write_csv(twse / "delisted_observations.csv",
        ["market", "stock_id", "company_name", "delisted_date", "security_type_verified",
         "known_at_event_time"],
        [["twse", "6423", "合成已終止上市甲", "2018-01-01", "False", "False"],
         ["twse", "6004", "合成已終止上市乙", "2004-01-01", "False", "False"]])
    manifest(twse, {
        "schema_version": 1, "scope": "twse_delisting_ex_post_reconnaissance",
        "state": "observed", "pit_entry_safe": False, "historical_membership_verified": False,
        "raw_sha256": sha256(twse_raw), "raw_bytes": len(twse_raw),
        "csv_sha256": sha256(twse_csv), "csv_bytes": len(twse_csv), "observations": 2,
    })

    codes = ["6004", "6488"] + [str(9000+i) for i in range(13)]
    entries = []
    for i, offset in enumerate((0, 10)):
        rows = [[code, "合成下櫃公司", "114-01-01", "合成原因", ""] for code in codes[offset:offset+10]]
        raw = json.dumps({"stat": "ok", "tables": [{
            "fields": ["股票代號", "公司名稱", "終止上櫃日期", "終止上櫃原因", "公司資料網址"],
            "data": rows, "totalCount": 15
        }]}, ensure_ascii=False).encode()
        name = f"{i:02d}_offset_{offset:05d}.json"
        (tpex / name).write_bytes(raw)
        entries.append({"offset": offset, "state": "page_rows_observed",
                        "raw_file": name, "raw_sha256": sha256(raw),
                        "raw_bytes": len(raw), "records_on_page": len(rows)})
    (tpex / "depth_manifest.json").write_text(json.dumps({
        "schema_version": 1, "scope": "five_depth_pages_not_complete_tpex",
        "report_total_count_unverified": 15, "planned_offsets": [0, 10],
        "full_pagination_completed": False, "historical_membership_verified": False,
        "point_in_time_verified": False, "observations": entries,
    }), encoding="utf-8")
    return current, twse, tpex


def test_realistic_code_overlap_leads_never_become_verified_transfers(tmp_path):
    c, w, t = sources(tmp_path)
    r = reconcile(c, w, t)
    assert r["counts"]["current_tpex_issuers"] == 3
    assert r["counts"]["twse_terminations"] == 2
    assert r["counts"]["sampled_tpex_terminations"] == 15
    assert r["counts"]["tpex_official_total_unverified"] == 15
    assert r["counts"]["code_candidate_counts"] == {
        "current_tpex_vs_twse_delisted": 1,
        "sampled_tpex_delisted_vs_twse_delisted": 1,
        "sampled_tpex_delisted_vs_current_tpex": 1,
    }
    assert {x["code"] for x in r["candidates"]} == {"6423", "6004", "6488"}
    assert all(x["same_issuer_verified"] == "False" for x in r["candidates"])
    assert r["point_in_time_membership_verified"] is False
    assert r["full_market_universe_verified"] is False


def test_source_replay_and_independent_gate_includes_hashes(tmp_path):
    c, w, t = sources(tmp_path)
    out = run(c, w, t, tmp_path / "out")
    assert out["status"] == "RECONCILIATION_REVIEW_ONLY"
    result = evaluate(out, c, w, t, tmp_path / "out")
    assert result["status"] == "STOP_REVIEW_REQUIRED"
    assert result["review_candidate_count"] == 3
    assert result["errors"] == []


def test_tampered_candidate_output_is_rejected(tmp_path):
    c, w, t = sources(tmp_path)
    r = run(c, w, t, tmp_path / "out")
    (tmp_path / "out" / "identity_review_candidates.csv").write_text("fake", encoding="utf-8")
    assert evaluate(r, c, w, t, tmp_path / "out")["status"] == "STOP_ERROR"


def test_source_raw_hash_mutation_detected_before_crossjoin(tmp_path):
    c, w, t = sources(tmp_path)
    (c / "source_current_tpex_issuers.csv").write_text("tampered", encoding="utf-8")
    r = run(c, w, t, tmp_path / "out")
    assert r["status"] == "STOP_ERROR"
    assert r["full_market_universe_verified"] is False


def test_tpex_missing_source_page_does_not_get_treated_as_zero_matches(tmp_path):
    c, w, t = sources(tmp_path)
    (t / "01_offset_00010.json").unlink()
    r = run(c, w, t, tmp_path / "out")
    assert r["status"] == "STOP_ERROR"


def test_tpex_unverified_full_pagination_flag_invalid(tmp_path):
    c, w, t = sources(tmp_path)
    path = t / "depth_manifest.json"
    m = json.loads(path.read_text())
    m["full_pagination_completed"] = True
    path.write_text(json.dumps(m))
    r = run(c, w, t, tmp_path / "out")
    assert r["status"] == "STOP_ERROR"


def test_lost_current_dataset_license_does_not_grant_other_permissions(tmp_path):
    c, w, t = sources(tmp_path)
    p = c / "manifest.json"
    x = json.loads(p.read_text())
    x["license_from_dataset_metadata"] = "UNVERIFIED"
    p.write_text(json.dumps(x))
    assert run(c, w, t, tmp_path / "out")["status"] == "STOP_ERROR"


def test_duplicate_current_code_does_not_infer_same_issuer(tmp_path):
    c, w, t = sources(tmp_path)
    path = c / "normalized_current_issuers.csv"
    rows = path.read_text()
    path.write_text(rows + rows.splitlines()[1] + "\n")
    x = json.loads((c / "manifest.json").read_text())
    x["normalized_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    x["normalized_bytes"] = len(path.read_bytes())
    x["record_count"] = 4
    manifest(c, x)
    assert run(c, w, t, tmp_path / "out")["status"] == "STOP_ERROR"


def test_spoofed_historical_pit_flag_rejected(tmp_path):
    c, w, t = sources(tmp_path)
    r = run(c, w, t, tmp_path / "out")
    r["point_in_time_membership_verified"] = True
    assert evaluate(r, c, w, t, tmp_path / "out")["status"] == "STOP_ERROR"
