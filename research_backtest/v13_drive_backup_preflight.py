"""Fail-closed private Drive OAuth check before FinMind daily source requests.

This does not renew revoked GitHub Secrets. It prevents further non-backed-up
source spending until the owner reauthorizes the existing Drive OAuth grant.
No credentials, tokens or provider error bodies are printed.
"""
from __future__ import annotations
import argparse
import os
import re
from typing import Callable, Mapping

REQUIRED = ("TW_VOLUME_GDRIVE_CLIENT_ID", "TW_VOLUME_GDRIVE_CLIENT_SECRET",
            "TW_VOLUME_GDRIVE_REFRESH_TOKEN", "TW_VOLUME_GDRIVE_FOLDER_ID")

def classify_probe_failure(error: BaseException) -> str:
    message = str(error).lower()
    if "invalid_grant" in message or "expired or revoked" in message:
        return "DRIVE_OAUTH_REAUTHORIZATION_REQUIRED"
    if "insufficientpermissions" in message or "insufficient permission" in message:
        return "DRIVE_FOLDER_PERMISSION_REVIEW_REQUIRED"
    return "DRIVE_PREFLIGHT_ERROR_REVIEW_REQUIRED"

def validate_environment(env: Mapping[str, str]) -> str:
    if any(not env.get(k) for k in REQUIRED):
        raise RuntimeError("DRIVE_OAUTH_SECRETS_OR_FOLDER_MISSING")
    folder = env["TW_VOLUME_GDRIVE_FOLDER_ID"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", folder):
        raise RuntimeError("DRIVE_FOLDER_ID_INVALID")
    return folder

def probe(env: Mapping[str, str], *,
          client_factory: Callable[[Mapping[str, str]], object] | None = None) -> dict:
    folder = validate_environment(env)
    if client_factory is None:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        credentials = Credentials(
            token=None, refresh_token=env["TW_VOLUME_GDRIVE_REFRESH_TOKEN"],
            token_uri="https://oauth2.googleapis.com/token",
            client_id=env["TW_VOLUME_GDRIVE_CLIENT_ID"],
            client_secret=env["TW_VOLUME_GDRIVE_CLIENT_SECRET"],
            scopes=["https://www.googleapis.com/auth/drive.file"],
        )
        drive = build("drive", "v3", credentials=credentials, cache_discovery=False)
    else:
        drive = client_factory(env)
    try:
        result = drive.files().list(
            q="'" + folder + "' in parents and trashed = false",
            fields="files(id),nextPageToken", pageSize=1,
        ).execute()
        if not isinstance(result, dict) or not isinstance(result.get("files"), list):
            raise RuntimeError("INVALID_FOLDER_LIST_RESPONSE")
    except Exception as exc:
        raise RuntimeError(classify_probe_failure(exc)) from None
    return {"status": "DRIVE_OAUTH_AND_FOLDER_QUERY_READY",
            "safe_to_start_source_download": True,
            "permanent_archive_completed": False, "no_finmind_requests": True}

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = probe(os.environ)
    except Exception as exc:
        label = str(exc)
        allowed = {"DRIVE_OAUTH_SECRETS_OR_FOLDER_MISSING", "DRIVE_FOLDER_ID_INVALID",
                   "DRIVE_OAUTH_REAUTHORIZATION_REQUIRED",
                   "DRIVE_FOLDER_PERMISSION_REVIEW_REQUIRED",
                   "DRIVE_PREFLIGHT_ERROR_REVIEW_REQUIRED"}
        if label not in allowed:
            label = "DRIVE_PREFLIGHT_ERROR_REVIEW_REQUIRED"
        parser.exit(2, label + ": STOP before FinMind GET; restore GitHub Drive OAuth Secret.\n")
    print(result["status"] + ": no FinMind quota used")

if __name__ == "__main__":
    main()
