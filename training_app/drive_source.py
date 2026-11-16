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


def fetch_pilot_zip(folder_id, service_account):
    if not isinstance(folder_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,}", folder_id):
        raise ValueError("Google Drive 資料夾 ID 不正確")
    # Lazy imports: local ZIP training still runs when Drive has not been set up.
    from google.oauth2 import service_account as google_sa
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload

    creds = google_sa.Credentials.from_service_account_info(
        parse_service_account(service_account), scopes=READONLY_SCOPE
    )
    api = build("drive", "v3", credentials=creds, cache_discovery=False)
    q = f"'{folder_id}' in parents and trashed = false and name = '{PILOT_NAME}'"
    response = api.files().list(
        q=q, fields="nextPageToken,files(id,name,mimeType,size)",
        page_size=10, supportsAllDrives=True, includeItemsFromAllDrives=True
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
