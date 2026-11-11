"""Synthetic cross-run checkpoint tests; never claim a remote backup was verified."""
import hashlib
import json
import zipfile

import pytest

from research_backtest.checkpoint_integrity import IntegrityError
from research_backtest.checkpoint_restore import restore
from research_backtest.cross_run_checkpoint import seal, validate


def test_synthetic_seal_restore_and_digest(tmp_path):
    root = tmp_path / "new"
    digest = seal(root)
    assert digest == hashlib.sha256((root / "checkpoint.zip").read_bytes()).hexdigest()
    assert (root / "checkpoint.sha256").read_text(encoding="ascii") == digest + "\n"
    with zipfile.ZipFile(root / "checkpoint.zip") as zf:
        assert sorted(zf.namelist()) == ["checkpoint_sha256.json", "synthetic_only.json"]
        assert json.loads(zf.read("synthetic_only.json"))["market_data"] is False
    result = restore(root / "checkpoint.zip", tmp_path / "different-run", digest)
    assert result["restored"] is True
    assert result["durable_backup_verified"] is False
    assert result["history_quality_verified"] is False


@pytest.mark.parametrize("source,current,digest", [
    ("", "2", "a" * 64),
    ("1", "1", "a" * 64),
    ("0", "2", "a" * 64),
    ("-1", "2", "a" * 64),
    ("1.0", "2", "a" * 64),
    ("1", "2", "ABC" * 21 + "A"),
    ("1", "2", "z" * 64),
])
def test_invalid_external_inputs_fail_closed(source, current, digest):
    with pytest.raises(IntegrityError):
        validate(source, current, digest)


def test_valid_distinct_run_inputs():
    validate("12345", "12346", "a" * 64)


def test_existing_directory_never_overwritten(tmp_path):
    root = tmp_path / "checkpoint"
    root.mkdir()
    with pytest.raises(IntegrityError):
        seal(root)


def test_wrong_archive_digest_rejected(tmp_path):
    seal(tmp_path / "checkpoint")
    with pytest.raises(IntegrityError):
        restore(tmp_path / "checkpoint" / "checkpoint.zip", tmp_path / "restored", "0" * 64)
    assert not (tmp_path / "restored").exists()


def test_separate_digest_file_never_fabricates_durable_backup(tmp_path):
    root = tmp_path / "sealed-fixture"
    digest = seal(root)
    digest_file = root / "checkpoint.sha256"
    assert digest_file.is_file()
    assert digest_file.read_text(encoding="ascii").strip() == digest
    with zipfile.ZipFile(root / "checkpoint.zip") as zf:
        assert "checkpoint.sha256" not in zf.namelist()
    result = restore(root / "checkpoint.zip", tmp_path / "restored-fixture",
                     digest_file.read_text(encoding="ascii").strip())
    assert result["restored"]
    assert result["durable_backup_verified"] is False
    assert result["history_quality_verified"] is False
