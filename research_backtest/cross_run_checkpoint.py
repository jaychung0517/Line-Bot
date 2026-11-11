"""Synthetic-only two-run checkpoint demo; no real market data or durable-backup claim."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

from research_backtest.checkpoint_integrity import IntegrityError, LEDGER, create, verify
from research_backtest.checkpoint_restore import restore


def validate(source_run_id: str, current_run_id: str, expected_sha256: str) -> None:
    if (not re.fullmatch(r"[1-9][0-9]{0,18}", source_run_id)
            or not re.fullmatch(r"[1-9][0-9]{0,18}", current_run_id)
            or source_run_id == current_run_id
            or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)):
        raise IntegrityError("Restore requires a distinct source run and independently pinned SHA256")


def seal(workdir: Path) -> str:
    if workdir.exists() or workdir.is_symlink():
        raise IntegrityError("Synthetic workdir must not exist")
    workdir.mkdir(parents=True)
    payload = workdir / "sealed"
    payload.mkdir()
    (payload / "synthetic_only.json").write_text(
        json.dumps({"synthetic_only": True, "market_data": False, "durable_backup_verified": False},
                   sort_keys=True) + "\n", encoding="utf-8")
    create(payload)
    verify(payload)
    archive = workdir / "checkpoint.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(payload.iterdir()):
            zf.write(path, path.name)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    # Outside of the ZIP, emitted as a SEPARATE immutable workflow artifact.
    # This is a cross-run transport check, not an independent trust authority
    # or long-term cloud backup.
    (workdir / "checkpoint.sha256").write_text(digest + "\n", encoding="ascii")
    result = restore(archive, workdir / "local-restore-proof", digest)
    if not result["restored"] or result["durable_backup_verified"]:
        raise IntegrityError("Synthetic restore safety flags invalid")
    print(json.dumps({"status": "SYNTHETIC_SEALED_ONLY", "zip_sha256": digest,
                      "source": "copy digest from THIS seal run log into a DIFFERENT restore run",
                      "durable_backup_verified": False, "history_quality_verified": False},
                     sort_keys=True))
    return digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seal", "validate"))
    parser.add_argument("--workdir", type=Path)
    parser.add_argument("--source-run-id", default="")
    parser.add_argument("--current-run-id", default="")
    parser.add_argument("--expected-sha256", default="")
    args = parser.parse_args()
    try:
        if args.mode == "seal":
            if args.workdir is None:
                raise IntegrityError("workdir required")
            seal(args.workdir)
        else:
            validate(args.source_run_id, args.current_run_id, args.expected_sha256)
            print("DISTINCT_RUN_AND_INDEPENDENT_SHA256_INPUTS_VALIDATED")
    except (IntegrityError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print(json.dumps({"status": "STOP_ERROR", "reason": str(exc)}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
