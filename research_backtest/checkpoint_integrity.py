"""Offline, fail-closed integrity ledger for a bounded research artifact directory.

An inventory proves byte consistency, NOT historical completeness, licensing,
or remote durable backup. No network, trading, or production dependencies.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path, PurePosixPath

LEDGER = "checkpoint_sha256.json"
MAX_FILES = 2000
MAX_BYTES = 256 * 1024 * 1024


class IntegrityError(ValueError):
    pass


def _files(root: Path) -> dict[str, dict]:
    if not root.is_dir() or root.is_symlink():
        raise IntegrityError("Checkpoint directory missing or symlinked")
    records = {}
    total = 0
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs:
            p = Path(base) / name
            if p.is_symlink():
                raise IntegrityError("Symlink directory prohibited")
        for name in files:
            p = Path(base) / name
            rel = p.relative_to(root).as_posix()
            if rel == LEDGER:
                continue
            if p.is_symlink() or not stat.S_ISREG(p.lstat().st_mode):
                raise IntegrityError("Non-regular checkpoint file prohibited")
            if len(records) >= MAX_FILES:
                raise IntegrityError("Checkpoint file limit exceeded")
            before = p.stat()
            total += before.st_size
            if total > MAX_BYTES:
                raise IntegrityError("Checkpoint byte limit exceeded")
            digest = hashlib.sha256()
            with p.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(block)
            after = p.stat()
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (
                    after.st_size, after.st_mtime_ns, after.st_ino):
                raise IntegrityError("Checkpoint file changed while hashing")
            records[rel] = {"bytes": before.st_size, "sha256": digest.hexdigest()}
    return dict(sorted(records.items()))


def create(root: Path) -> dict:
    """Exclusive ledger creation: never overwrite previous integrity evidence."""
    records = _files(root)
    if not records:
        raise IntegrityError("Empty checkpoint cannot be sealed")
    result = {"schema_version": 1, "scope": "offline_integrity_only",
              "durable_backup_verified": False, "history_quality_verified": False,
              "files": records}
    target = root / LEDGER
    payload = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    try:
        with target.open("xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError as exc:
        raise IntegrityError("Ledger exists: verify rather than overwrite") from exc
    return result


def verify(root: Path) -> dict:
    target = root / LEDGER
    if target.is_symlink() or not target.is_file():
        raise IntegrityError("Missing or symlinked ledger")
    try:
        ledger = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise IntegrityError("Invalid ledger JSON") from exc
    if (not isinstance(ledger, dict) or ledger.get("schema_version") != 1
            or ledger.get("scope") != "offline_integrity_only"
            or ledger.get("durable_backup_verified") is not False
            or ledger.get("history_quality_verified") is not False
            or not isinstance(ledger.get("files"), dict)):
        raise IntegrityError("Unexpected ledger schema or unsupported safety flags")
    expected = ledger["files"]
    for key, value in expected.items():
        path = PurePosixPath(key)
        if (not isinstance(key, str) or path.is_absolute()
                or any(part in (".", "..") for part in path.parts)
                or path.as_posix() != key or key == LEDGER
                or not isinstance(value, dict)
                or type(value.get("bytes")) is not int or value["bytes"] < 0
                or not isinstance(value.get("sha256"), str)
                or len(value["sha256"]) != 64
                or any(ch not in "0123456789abcdef" for ch in value["sha256"])):
            raise IntegrityError("Unsafe ledger path or invalid digest record")
    observed = _files(root)
    if observed != expected:
        raise IntegrityError("Checkpoint contents differ from sealed SHA256 inventory")
    return {"status": "INTEGRITY_VERIFIED_ONLY", "files": len(observed),
            "bytes": sum(x["bytes"] for x in observed.values()),
            "durable_backup_verified": False, "history_quality_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("seal", "verify"))
    parser.add_argument("--dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = create(args.dir) if args.command == "seal" else verify(args.dir)
    except (IntegrityError, OSError) as exc:
        print(json.dumps({"status": "STOP_ERROR", "reason": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
