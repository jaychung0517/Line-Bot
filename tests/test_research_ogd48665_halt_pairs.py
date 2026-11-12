"""No-network OGD 48665 candidate-pair and current-source membership safety tests."""
from __future__ import annotations
import csv
import json

from research_backtest.tpex_ogd_halt_history import run as run_halts
from research_backtest.tpex_ogd_issuer_snapshot import run as run_issuer
from research_backtest.ogd48665_halt_pairs import compare, run
from research_backtest.ogd48665_halt_pairs_gate import evaluate

HALT_HEADER = ("資料日期,編號,證券代號,證券名稱,"
               "暫停交易日期,暫停交易時間,恢復交易日期,恢復交易時間\n")


def make_halt(rows):
    return (HALT_HEADER + "\n".join(
        ",".join(map(str, row)) for row in rows) + "\n").encode("utf-8-sig")


def standard_rows():
    return [
        ("115", "1", "1788", "合成公司", "1150618", "080000", "", ""),
        ("115", "2", "1788", "合成公司", "", "", "1150622", "080000"),
        ("115", "3", "19094", "合成債券", "1150812", "080000", "", ""),
        ("115", "4", "19094", "合成債券", "", "", "1150813", "080000"),
        ("115", "5", "3426", "合成上市前", "1150210", "080000", "", ""),
        ("115", "6", "3426", "合成上市前", "", "", "1150211", "080000"),
    ]


def fixtures(tmp_path, rows=None):
    halts = tmp_path / "halts"
    issuer = tmp_path / "current"
    raw = make_halt(standard_rows() if rows is None else rows)
    source = run_halts(halts, downloader=lambda: (raw, 1))
    assert source["state"] == "announcement_rows_observed"
    issuer_csv = (
        "出表日期,公司代號,公司名稱,營利事業統一編號,上櫃日期\n"
        "115/11/12,1788,合成上櫃公司,12345678,114/01/01\n"
        "115/11/12,8069,其他上櫃公司,22222222,114/01/01\n"
    ).encode("utf-8-sig")
    source2 = run_issuer(issuer, downloader=lambda: (issuer_csv, 1))
    assert source2["state"] == "issuer_snapshot_observed"
    return halts, issuer


def test_pairs_derive_only_from_both_record_types_and_date_order(tmp_path):
    h, c = fixtures(tmp_path)
    result = compare(h, c)
    assert result["status"] == "CANDIDATE_PAIRS_ONLY"
    assert result["source_is_2026_only"] is True
    assert result["counts"]["source_rows"] == 6
    assert result["counts"]["source_security_code_groups"] == 3
    assert result["counts"]["candidate_pairs"] == 3
    assert result["counts"]["unresolved_groups"] == 0
    assert result["counts"]["four_digit_format_codes"] == 2
    assert result["counts"]["four_digit_current_snapshot_matches"] == 1
    assert result["counts"]["four_digit_absent_from_current_snapshot"] == 1
    assert result["counts"]["calendar_day_interval_distribution"] == {"1": 2, "4": 1}
    assert all(p["point_in_time_verified"] == "False" for p in result["pairs"])
    assert all(p["ordinary_share_verified"] == "False" for p in result["pairs"])
    assert result["historical_all_years_verified"] is False


def test_independent_gate_replays_both_raw_source_hashes(tmp_path):
    h, c = fixtures(tmp_path)
    folder = tmp_path / "result"
    report = run(h, c, folder)
    assert report["status"] == "CANDIDATE_PAIRS_ONLY"
    verdict = evaluate(report, h, c, folder)
    assert verdict["status"] == "STOP_REVIEW_REQUIRED"
    assert verdict["errors"] == []
    assert verdict["source_candidate_pairs"] == 3
    assert not verdict["next_stage_started"]


def test_source_tamper_rejected_before_pairing(tmp_path):
    h, c = fixtures(tmp_path)
    (h / "raw_halt_announcements.csv").write_text("altered", encoding="utf-8")
    report = run(h, c, tmp_path / "out")
    assert report["status"] == "STOP_ERROR"


def test_current_company_source_tamper_rejected(tmp_path):
    h, c = fixtures(tmp_path)
    (c / "normalized_current_issuers.csv").write_text("fake", encoding="utf-8")
    report = run(h, c, tmp_path / "out")
    assert report["status"] == "STOP_ERROR"


def test_ambiguous_duplicate_start_is_quarantined_not_paired(tmp_path):
    rows = standard_rows()
    rows.append(("115", "7", "1788", "合成公司", "1150620", "080000", "", ""))
    h, c = fixtures(tmp_path, rows=rows)
    result = compare(h, c)
    assert result["counts"]["candidate_pairs"] == 2
    assert result["counts"]["unresolved_groups"] == 1
    assert result["unresolved"][0]["reason"] == "ambiguous_event_count"
    assert "1788" not in {p["code"] for p in result["pairs"]}


def test_reverse_resume_date_is_quarantined(tmp_path):
    rows = standard_rows()
    row = list(rows[1])
    row[6] = "1150616"
    rows[1] = tuple(row)
    h, c = fixtures(tmp_path, rows=rows)
    result = compare(h, c)
    assert result["counts"]["candidate_pairs"] == 2
    assert result["counts"]["unresolved_groups"] == 1
    assert result["unresolved"][0]["reason"] == "resume_before_halt"


def test_absence_from_current_snapshot_not_interpreted_as_delisting(tmp_path):
    h, c = fixtures(tmp_path)
    r = compare(h, c)
    unmatched = [p for p in r["pairs"] if p["code"] == "3426"][0]
    assert unmatched["present_in_current_tpex_snapshot"] == "False"
    assert unmatched["ordinary_share_verified"] == "False"
    assert not r["historical_all_years_verified"]


def test_tampered_candidate_file_fails_independent_gate(tmp_path):
    h, c = fixtures(tmp_path)
    out = tmp_path / "result"
    data = run(h, c, out)
    (out / "candidate_intervals.csv").write_text("fake", encoding="utf-8")
    assert evaluate(data, h, c, out)["status"] == "STOP_ERROR"


def test_fabricated_market_tradability_or_pit_flag_rejected(tmp_path):
    h, c = fixtures(tmp_path)
    out = tmp_path / "result"
    data = run(h, c, out)
    data["point_in_time_verified"] = True
    assert evaluate(data, h, c, out)["status"] == "STOP_ERROR"
    data["point_in_time_verified"] = False
    data["daily_tradability_verified"] = True
    assert evaluate(data, h, c, out)["status"] == "STOP_ERROR"


def test_alphanumeric_security_is_never_ordinary_stock_by_default(tmp_path):
    rows = standard_rows()
    rows[2] = ("115", "3", "72597U", "合成非股票", "1150812", "080000", "", "")
    rows[3] = ("115", "4", "72597U", "合成非股票", "", "", "1150813", "080000")
    h, c = fixtures(tmp_path, rows=rows)
    r = compare(h, c)
    p = next(p for p in r["pairs"] if p["code"] == "72597U")
    assert p["four_digit_format_candidate"] == "False"
    assert p["ordinary_share_verified"] == "False"
    assert r["counts"]["four_digit_format_codes"] == 2


def test_lost_prior_artifact_cannot_be_replaced_by_empty_rows(tmp_path):
    h, c = fixtures(tmp_path)
    (h / "manifest.json").unlink()
    assert run(h, c, tmp_path / "result")["status"] == "STOP_ERROR"
