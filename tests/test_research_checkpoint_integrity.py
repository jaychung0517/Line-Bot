"""Offline integrity checkpoint regressions; never touches production files."""
import json

import pytest

from research_backtest.checkpoint_integrity import IntegrityError, create, verify, LEDGER


def test_seal_verify_and_refuse_overwrite(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "response.json").write_bytes(b'{"stat":"OK"}')
    sealed = create(tmp_path)
    assert sealed["durable_backup_verified"] is False
    assert verify(tmp_path)["status"] == "INTEGRITY_VERIFIED_ONLY"
    with pytest.raises(IntegrityError, match="exists"):
        create(tmp_path)


def test_tamper_and_unlisted_file_fail_closed(tmp_path):
    p = tmp_path / "sample.csv"
    p.write_text("date,volume\\n", encoding="utf-8")
    create(tmp_path)
    p.write_text("date,volume\\n2025,1\\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="differ"):
        verify(tmp_path)
    p.write_text("date,volume\\n", encoding="utf-8")
    (tmp_path / "extra").write_text("unexpected", encoding="utf-8")
    with pytest.raises(IntegrityError, match="differ"):
        verify(tmp_path)


def test_missing_and_traversal_ledger_rejected(tmp_path):
    with pytest.raises(IntegrityError, match="Missing"):
        verify(tmp_path)
    (tmp_path / "raw").write_bytes(b"x")
    create(tmp_path)
    ledger = json.loads((tmp_path / LEDGER).read_text())
    ledger["files"]["../escape"] = ledger["files"].pop("raw")
    (tmp_path / LEDGER).write_text(json.dumps(ledger))
    with pytest.raises(IntegrityError, match="Unsafe"):
        verify(tmp_path)


def test_symlinks_rejected(tmp_path):
    (tmp_path / "real").write_bytes(b"x")
    link = tmp_path / "alias"
    try:
        link.symlink_to(tmp_path / "real")
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks unsupported")
    with pytest.raises(IntegrityError, match="Non-regular"):
        create(tmp_path)


def test_empty_and_safety_flag_fails(tmp_path):
    with pytest.raises(IntegrityError, match="Empty"):
        create(tmp_path)
    (tmp_path / "raw").write_bytes(b"x")
    create(tmp_path)
    ledger = json.loads((tmp_path / LEDGER).read_text())
    ledger["durable_backup_verified"] = True
    (tmp_path / LEDGER).write_text(json.dumps(ledger))
    with pytest.raises(IntegrityError, match="schema"):
        verify(tmp_path)
