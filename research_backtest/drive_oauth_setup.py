"""One-time local Google OAuth consent: create app-owned Drive folder; optionally set GitHub secrets.
Requires: pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib
NEVER run on GitHub Actions: it opens your local browser. Never commit OAuth credentials.
"""
from __future__ import annotations
import argparse
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys

SCOPE = "https://www.googleapis.com/auth/drive.file"
SECRETS = (
    "TW_VOLUME_GDRIVE_CLIENT_ID",
    "TW_VOLUME_GDRIVE_CLIENT_SECRET",
    "TW_VOLUME_GDRIVE_REFRESH_TOKEN",
)


def gh_set(repo: str, name: str, value: str, kind: str = "secret") -> None:
    """Send value only via STDIN, never put secrets in process arguments or logs."""
    args = ["gh", kind, "set", name, "--repo", repo]
    result = subprocess.run(args, input=value, text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"gh {kind} set {name} failed: {result.stderr.strip()}")




def validate_existing_folder_id(value: str) -> str:
    """Only permit opaque Drive folder IDs (never URLs or path traversal)."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", value):
        raise ValueError("Invalid existing Drive folder ID")
    return value

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oauth-client-json", required=True, type=Path,
                        help="Google Cloud Desktop OAuth client JSON, on your computer only")
    parser.add_argument("--repo", default="jaychung0517/Line-Bot")
    parser.add_argument("--folder-name", default="TW_Volume_Research_Auto_Upload")
    parser.add_argument("--existing-folder-id", default="", help="Reauthorize the SAME app-created backup folder instead of creating a new one")
    parser.add_argument("--configure-github", action="store_true",
                        help="Use logged-in GitHub CLI to set Secrets and a folder ID variable")
    args = parser.parse_args()

    if not args.oauth_client_json.is_file():
        parser.error("OAuth Desktop client JSON file does not exist")
    if args.configure_github:
        if not shutil.which("gh"):
            parser.error("Install GitHub CLI and run 'gh auth login' first")
        status = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
        if status.returncode:
            parser.error("GitHub CLI is not logged in. Run 'gh auth login' first.")

    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseUpload

    config = json.loads(args.oauth_client_json.read_text(encoding="utf-8"))
    desktop = config.get("installed")
    if not desktop or not desktop.get("client_id") or not desktop.get("client_secret"):
        parser.error("JSON must be a Google OAuth 'Desktop app' client file")

    flow = InstalledAppFlow.from_client_secrets_file(str(args.oauth_client_json), [SCOPE])
    creds = flow.run_local_server(port=0, open_browser=True, prompt="consent", access_type="offline")
    if not creds.refresh_token:
        raise RuntimeError("Google did not issue an offline refresh token; check consent/prompt settings")
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)

    if args.existing_folder_id:
        folder_id = validate_existing_folder_id(args.existing_folder_id)
        folder = drive.files().get(
            fileId=folder_id, fields="id,name,mimeType,trashed"
        ).execute()
        if (folder.get("id") != folder_id or
                folder.get("mimeType") != "application/vnd.google-apps.folder" or
                folder.get("trashed") is True):
            raise RuntimeError("Original owner-private Drive backup folder is missing or not accessible")
    else:
        folder = drive.files().create(body={
            "name": args.folder_name,
            "mimeType": "application/vnd.google-apps.folder",
        }, fields="id,name,webViewLink").execute()
        folder_id = folder["id"]

    # Verify the identity can actually upload content using the LIMITED drive.file scope.
    probe = b"TW volume research OAuth upload probe; no sensitive data.\n"
    media = MediaIoBaseUpload(io.BytesIO(probe), mimetype="text/plain", resumable=False)
    receipt = drive.files().create(
        body={"name": "oauth_upload_probe.txt", "parents": [folder_id]},
        media_body=media, fields="id,name,size",
    ).execute()
    if int(receipt.get("size", -1)) != len(probe):
        raise RuntimeError("Probe upload size mismatch: review Drive API permissions")

    vals = (desktop["client_id"], desktop["client_secret"], creds.refresh_token)
    if args.configure_github:
        for key, val in zip(SECRETS, vals):
            gh_set(args.repo, key, val, "secret")
        gh_set(args.repo, "TW_VOLUME_GDRIVE_FOLDER_ID", folder_id, "variable")
        print("GitHub Secrets (3) and folder ID Variable (1) set successfully.")
    else:
        outdir = Path.home() / ".tw_volume_research"
        outdir.mkdir(mode=0o700, exist_ok=True)
        output = outdir / "drive_oauth_secrets.json"
        # This file is outside the repository. Keep private and remove once values are saved.
        fd = os.open(str(output), os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({**dict(zip(SECRETS, vals)), "TW_VOLUME_GDRIVE_FOLDER_ID": folder_id}, f, indent=2)
        print(f"GitHub values written locally (DO NOT SHARE): {output}")
        print("Add 3 Secrets and 1 Variable via GitHub Settings -> Secrets and variables -> Actions.")
        print("Delete the local file after GitHub configuration is verified.")

    if args.existing_folder_id:
        print("Reused original app-created private Drive backup folder (no duplicate folder created):")
    else:
        print("New upload folder (created under My Drive root):")
    print("https://drive.google.com/drive/folders/" + folder_id)
    if not args.existing_folder_id:
        print("You may manually MOVE this app-created folder into TW_Stock_Volume_Backtest.")
    print("Do not give your full Drive scope or send OAuth tokens in chat.")


if __name__ == "__main__":
    main()
