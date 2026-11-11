"""Offline ZIP restore security and integrity regression fixtures."""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from research_backtest.checkpoint_integrity import IntegrityError, create
from research_backtest.checkpoint_restore import restore


def make_zip(tmp_path, entries):
    archive = tmp_path / "snapshot.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return archive, hashlib.sha256(archive.read_bytes()).hexdigest()


def fixture(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / "bars.csv").write_text("synthetic only\\n")
    create(root)
    return [(p.name, p.read_bytes()) for p in root.iterdir()]


def test_valid_restore(tmp_path):
    archive, digest = make_zip(tmp_path, fixture(tmp_path))
    result = restore(archive, tmp_path / "restored", digest)
    assert result["status"] == "INTEGRITY_VERIFIED_ONLY"
    assert result["durable_backup_verified"] is False
    assert (tmp_path / "restored" / "bars.csv").exists()


@pytest.mark.parametrize("bad_name", ["../outside", "/absolute", "a/../../escape", "a\\evil"])
def test_path_rejected(tmp_path, bad_name):
    archive, digest = make_zip(tmp_path, fixture(tmp_path) + [(bad_name, b"x")])
    with pytest.raises(IntegrityError):
        restore(archive, tmp_path / "restored", digest)
    assert not (tmp_path / "restored").exists()


def test_modified_archive_digest_rejected(tmp_path):
    archive, digest = make_zip(tmp_path, fixture(tmp_path))
    archive.write_bytes(archive.read_bytes() + b"tampered")
    with pytest.raises(IntegrityError, match="SHA256"):
        restore(archive, tmp_path / "restored", digest)


def test_internal_tamper_rejected(tmp_path):
    entries = fixture(tmp_path)
    entries = [(name, b"wrong" if name == "bars.csv" else data) for name, data in entries]
    archive, digest = make_zip(tmp_path, entries)
    with pytest.raises(IntegrityError):
        restore(archive, tmp_path / "restored", digest)


def test_duplicate_rejected(tmp_path):
    entries = fixture(tmp_path)
    with pytest.warns(UserWarning):
        archive, digest = make_zip(tmp_path, entries + [entries[0]])
    with pytest.raises(IntegrityError):
        restore(archive, tmp_path / "restored", digest)


def test_destination_collision(tmp_path):
    archive, digest = make_zip(tmp_path, fixture(tmp_path))
    dest = tmp_path / "restored"
    dest.mkdir()
    with pytest.raises(IntegrityError, match="destination"):
        restore(archive, dest, digest)


def test_missing_ledger_rejected(tmp_path):
    archive, digest = make_zip(tmp_path, [("bars.csv", b"test")])
    with pytest.raises(IntegrityError, match="ledger"):
        restore(archive, tmp_path / "restored", digest)
