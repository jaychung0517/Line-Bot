"""Read ONLY the specific verified pilot ZIP from an explicitly shared private Drive folder.

The ChatGPT-connected Drive account does not grant credentials to an independently
running Streamlit app. Configure a Google service-account JSON secret and share
the private folder with that service account as a Viewer.
"""
import io
import json
import re
from collections.abc import Mapping

PILOT_NAME = "TW_V13_SideStudy_32_Charts_8Success_8Failure_E0_E3_20261116.zip"
MAX_BYTES = 30_000_000
READONLY_SCOPE = ["https://www.googleapis.com/auth/drive.readonly"]


def parse_service_account(value):
    if isinstance(value, Mapping):
        info = dict(value)
    elif isinstance(value, str):
        info = json.loads(value)
    else:
        raise ValueError("Google Drive 服務帳號憑證格式不正確")
    if info.get("type") != "service_account" or not info.get("client_email") or not info.get("private_key"):
        raise ValueError("需要完整的 Google service account JSON")
    return info


def oauth_user_credentials(details):
    """Short-lived access tokens are refreshed using the user's offline grant.

    The long-lived refresh token must only be supplied from private cloud
    Secrets, never GitHub code, downloaded case ZIPs or logs.
    """
    if not isinstance(details, Mapping):
        raise ValueError("個人 OAuth 憑證設定格式不正確")
    keys = ("client_id", "client_secret", "refresh_token")
    if any(not isinstance(details.get(k), str) or not details.get(k).strip() for k in keys):
        raise ValueError("Google OAuth 缺少 Client ID、Client Secret 或 Refresh Token")
    from google.oauth2.credentials import Credentials
    return Credentials(
        token=None,
        refresh_token=details["refresh_token"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=details["client_id"],
        client_secret=details["client_secret"],
        scopes=READONLY_SCOPE,
    )


def fetch_pilot_zip(folder_id, service_account=None, oauth_user=None):
    """Read one immutable, expected-name 16-case ZIP; no writes to Drive."""
    if not isinstance(folder_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,}", folder_id):
        raise ValueError("Google Drive 資料夾 ID 不正確")
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload

    if oauth_user is not None:
        creds = oauth_user_credentials(oauth_user)
    elif service_account is not None:
        from google.oauth2 import service_account as google_sa
        creds = google_sa.Credentials.from_service_account_info(
            parse_service_account(service_account), scopes=READONLY_SCOPE
        )
    else:
        raise ValueError("尚未提供 Google Drive 授權方式")

    api = build("drive", "v3", credentials=creds, cache_discovery=False)
    q = f"'{folder_id}' in parents and trashed = false and name = '{PILOT_NAME}'"
    response = api.files().list(
        q=q, fields="nextPageToken,files(id,name,mimeType,size)",
        pageSize=10, supportsAllDrives=True, includeItemsFromAllDrives=True
    ).execute()
    matches = [f for f in response.get("files", []) if
               f.get("name") == PILOT_NAME and f.get("mimeType") == "application/zip"]
    if len(matches) != 1:
        raise ValueError("找不到唯一的首批 16 案例 ZIP；請檢查資料夾權限")
    f = matches[0]
    if int(f.get("size", MAX_BYTES + 1)) > MAX_BYTES:
        raise ValueError("ZIP 超過安全大小限制")
    buff = io.BytesIO()
    downloader = MediaIoBaseDownload(buff, api.files().get_media(fileId=f["id"]),
                                   chunksize=1024 * 1024)
    done = False
    while not done:
        _, done = downloader.next_chunk()
        if buff.tell() > MAX_BYTES:
            raise ValueError("ZIP 實際下載超過安全大小限制")
    return buff.getvalue()
