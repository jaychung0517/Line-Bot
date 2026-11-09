"""Archive auditable research outputs and upload with user OAuth to an app-created Drive folder.
Only executed from trusted workflow_dispatch after local one-time OAuth setup.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import zipfile

SCOPE = "https://www.googleapis.com/auth/drive.file"
REQUIRED = (
    "TW_VOLUME_GDRIVE_CLIENT_ID",
    "TW_VOLUME_GDRIVE_CLIENT_SECRET",
    "TW_VOLUME_GDRIVE_REFRESH_TOKEN",
)


def hash_file(file: Path, algorithm: str = "sha256") -> str:
    h = hashlib.new(algorithm)
    with file.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_archive(source: Path, target: Path, run_id: str) -> dict:
    """Deterministic ZIP and an independent per-file SHA256 integrity manifest."""
    source = source.resolve(strict=True)
    if not source.is_dir():
        raise ValueError("Source is not a directory")
    files = sorted(p for p in source.rglob("*") if p.is_file())
    if not files:
        raise ValueError("Refusing to upload an empty research-output directory")
    entries: list[dict] = []
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            if path.is_symlink() or not path.resolve().is_relative_to(source):
                raise ValueError("Do not archive symlinks or files outside source")
            rel = path.relative_to(source).as_posix()
            # Don't upload credentials accidentally if research outputs are misconfigured.
            if rel.startswith(".") or any(part.lower() in ("secrets", ".git", ".env") for part in Path(rel).parts):
                raise ValueError(f"Unsafe research output path: {rel}")
            digest = hash_file(path)
            entries.append({"path": rel, "bytes": path.stat().st_size, "sha256": digest})
            zi = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o600 << 16
            with path.open("rb") as f:
                archive.writestr(zi, f.read())
        manifest = {"project": "tw_volume_research", "run_id": run_id, "files": entries}
        zi = zipfile.ZipInfo("_backup_integrity.json", date_time=(1980, 1, 1, 0, 0, 0))
        zi.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(zi, json.dumps(manifest, sort_keys=True, ensure_ascii=False, indent=2).encode("utf-8"))
    return {"sha256": hash_file(target), "md5": hash_file(target, "md5"), "bytes": target.stat().st_size,
            "file_count": len(files), "integrity": manifest}


def validate_inputs(folder_id: str, filename: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", folder_id):
        raise ValueError("Invalid target folder ID")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}\\.zip", filename):
        raise ValueError("Unsafe archive filename")


def upload(source: Path, folder_id: str, filename: str, run_id: str) -> dict:
    validate_inputs(folder_id, filename)
    absent = [name for name in REQUIRED if not os.getenv(name)]
    if absent:
        raise RuntimeError("Missing GitHub Secrets: " + ", ".join(absent))
    # Required only for authenticated Drive upload; dry archive generation has no Google dependency.
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    with tempfile.TemporaryDirectory() as tmp:
        archive_path = Path(tmp) / filename
        detail = build_archive(source, archive_path, run_id)
        creds = Credentials(
            token=None,
            refresh_token=os.environ["TW_VOLUME_GDRIVE_REFRESH_TOKEN"],
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["TW_VOLUME_GDRIVE_CLIENT_ID"],
            client_secret=os.environ["TW_VOLUME_GDRIVE_CLIENT_SECRET"],
            scopes=[SCOPE],
        )
        drive = build("drive", "v3", credentials=creds, cache_discovery=False)
        # With drive.file the app only sees files it created/opened.
        query = "'" + folder_id + "' in parents and name = '" + filename + "' and trashed = false"
        existing = drive.files().list(q=query, fields="files(id,name,md5Checksum,size),nextPageToken",page_size=100).execute().get("files", [])
        if len(existing) > 1:
            raise RuntimeError("Multiple same-name archives exist: refusing ambiguous overwrite")
        if existing:
            existing_meta = existing[0]
            if existing_meta.get("md5Checksum") != detail["md5"] or int(existing_meta.get("size", -1)) != detail["bytes"]:
                raise RuntimeError("Existing archive name has different bytes; refusing overwrite")
            return {"status": "already_verified", "file_id": existing_meta["id"], **detail}
        media = MediaFileUpload(str(archive_path), mimetype="application/zip", resumable=True,
                                chunksize=5 * 1024 * 1024)
        request = drive.files().create(body={
            "name": filename, "parents": [folder_id], "mimeType": "application/zip",
            "appProperties": {"project": "tw_volume_research", "run_id": str(run_id), "sha256": detail["sha256"]},
        }, media_body=media, fields="id,name,size,md5Checksum,parents")
        uploaded = None
        while uploaded is None:
            _, uploaded = request.next_chunk()
        file_id = uploaded["id"]
        # Readback and verification: fail run if missing/different, never delete old backups.
        check = drive.files().get(fileId=file_id, fields="id,name,size,md5Checksum,parents").execute()
        if (check.get("md5Checksum") != detail["md5"] or
            int(check.get("size", -1)) != detail["bytes"] or folder_id not in check.get("parents", [])):
            raise RuntimeError("Google Drive readback size, parent, or hash verification failed")
        return {"status": "uploaded_verified", "file_id": file_id, **detail}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=Path("research-output"))
    parser.add_argument("--folder-id", default=os.getenv("TW_VOLUME_GDRIVE_FOLDER_ID", ""))
    parser.add_argument("--run-id", default=os.getenv("GITHUB_RUN_ID", "local"))
    parser.add_argument("--filename", default="")
    args = parser.parse_args()
    filename = args.filename or ("tw-volume-phase1-" + re.sub(r"[^0-9A-Za-z_-]", "_", args.run_id) + ".zip")
    result = upload(args.source_dir, args.folder_id, filename, args.run_id)
    # Never print credentials. Print only metadata and hashes.
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
