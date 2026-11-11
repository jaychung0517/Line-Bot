"""Fail-closed offline restore of a bounded ZIP checkpoint, not durable backup proof.

The ZIP is untrusted. A SHA256 supplied independently of the ZIP is mandatory:
an in-archive checksum alone cannot detect replacement of the whole archive.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from research_backtest.checkpoint_integrity import (
    IntegrityError, LEDGER, MAX_BYTES, MAX_FILES, verify,
)

MAX_ARCHIVE_BYTES = 256 * 1024 * 1024


def restore(archive: Path, destination: Path, expected_archive_sha256: str) -> dict:
    """Restore only after independent ZIP digest and internal ledger checks.

    Destination must not exist. No path traversal, links, encrypted entries,
    duplicates, unbounded decompression or partial published restore.
    """
    if not re.fullmatch(r"[0-9a-f]{64}", expected_archive_sha256):
        raise IntegrityError("Independent ZIP SHA256 must be 64 lowercase hex characters")
    if archive.is_symlink() or not archive.is_file():
        raise IntegrityError("Archive missing or symlinked")
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise IntegrityError("Archive exceeds size limit")
    digest = hashlib.sha256()
    with archive.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_archive_sha256:
        raise IntegrityError("Independent ZIP SHA256 mismatch")
    if destination.exists() or destination.is_symlink():
        raise IntegrityError("Restore destination must not exist")
    if not destination.parent.is_dir() or destination.parent.is_symlink():
        raise IntegrityError("Restore parent must be a real directory")
    staging = Path(tempfile.mkdtemp(prefix=".checkpoint-restore-", dir=destination.parent))
    try:
        with zipfile.ZipFile(archive) as zf:
            infos = zf.infolist()
            if not 1 <= len(infos) <= MAX_FILES + 1:
                raise IntegrityError("Archive entry count exceeds limit")
            seen = set()
            total = 0
            for info in infos:
                name = info.filename
                path = PurePosixPath(name)
                mode = (info.external_attr >> 16) & 0xFFFF
                file_type = stat.S_IFMT(mode)
                if (not name or "\\" in name or name.startswith("/")
                        or name.endswith("/") or "\x00" in name
                        or any(part in (".", "..", "") for part in name.split("/"))
                        or path.as_posix() != name or name in seen
                        or info.flag_bits & 0x1
                        or file_type not in (0, stat.S_IFREG)):
                    raise IntegrityError("Unsafe, duplicate or unsupported ZIP member")
                seen.add(name)
                total += info.file_size
                if total > MAX_BYTES + 1024 * 1024:
                    raise IntegrityError("Uncompressed archive exceeds limit")
                if info.compress_size == 0 and info.file_size:
                    raise IntegrityError("Invalid compression ratio")
                if info.compress_size and info.file_size > info.compress_size * 1000:
                    raise IntegrityError("Excessive decompression ratio")
            if LEDGER not in seen:
                raise IntegrityError("ZIP missing checkpoint ledger")
            for info in infos:
                target = staging.joinpath(*PurePosixPath(info.filename).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                if target.stat().st_size != info.file_size:
                    raise IntegrityError("ZIP entry length mismatch")
        result = verify(staging)
        os.rename(staging, destination)
        return {**result, "archive_sha256": expected_archive_sha256,
                "restored": True, "durable_backup_verified": False}
    except Exception:
        shutil.rmtree(staging)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    try:
        result = restore(args.archive, args.destination, args.expected_sha256)
    except (IntegrityError, OSError, ValueError, zipfile.BadZipFile, EOFError) as exc:
        print(json.dumps({"status": "STOP_ERROR", "reason": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
