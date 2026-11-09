"""Offline regression tests for readback-verified Drive archive builder."""
import json
import zipfile
import pytest
from research_backtest.drive_backup import build_archive, validate_inputs


def test_deterministic_archive_hashes(tmp_path):
    src = tmp_path / "research-output"
    src.mkdir()
    (src / "events.csv").write_text("date,stock_id\n2026-11-06,2330\n", encoding="utf-8")
    (src / "raw").mkdir()
    (src / "raw" / "2330.csv").write_text("open,close\n100,101\n", encoding="utf-8")
    first = build_archive(src, tmp_path / "one.zip", "my-test-run")
    second = build_archive(src, tmp_path / "two.zip", "my-test-run")
    assert first["sha256"] == second["sha256"] and first["file_count"] == 2
    with zipfile.ZipFile(tmp_path / "one.zip") as z:
        manifest = json.loads(z.read("_backup_integrity.json"))
        assert {x["path"] for x in manifest["files"]} == {"events.csv","raw/2330.csv"}
        assert len(manifest["files"][0]["sha256"]) == 64


def test_refuses_unsafe_inputs(tmp_path):
    root = tmp_path / "research-output"
    root.mkdir()
    with pytest.raises(ValueError, match="empty"):
        build_archive(root, tmp_path / "empty.zip", "r1")
    (root / ".env").write_text("TOKEN=secret", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe"):
        build_archive(root, tmp_path / "unsafe.zip", "r2")


def test_archive_filename_and_folder_guards():
    validate_inputs("ABCDEF123456abcdef", "tw-volume-phase1-123.zip")
    for filename in ("bad.zip.exe", "../bad.zip", "x'.zip"):
        with pytest.raises(ValueError):
            validate_inputs("ABCDEF123456abcdef", filename)
    with pytest.raises(ValueError):
        validate_inputs("../not_a_folder", "run.zip")
