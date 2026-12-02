"""影子掃描：把 CSV 與成績單上傳到 Drive（OAuth drive.file，只能存取本 app 建立的資料夾）。

在 TW_VOLUME_GDRIVE_FOLDER_ID（app 建立的研究資料夾）底下建立／重用子資料夾「V2_影子掃描」，同名檔案就地更新（Drive 保留版本）。
用法：python -m research_v2.shadow.drive --parent FOLDER_ID FILE [FILE ...]
"""
import argparse
import mimetypes
import os
from pathlib import Path

SUBFOLDER = "V2_影子掃描"
FOLDER_MIME = "application/vnd.google-apps.folder"


def service_from_env():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    cred = Credentials(None, refresh_token=os.environ["TW_VOLUME_GDRIVE_REFRESH_TOKEN"],
                       token_uri="https://oauth2.googleapis.com/token",
                       client_id=os.environ["TW_VOLUME_GDRIVE_CLIENT_ID"],
                       client_secret=os.environ["TW_VOLUME_GDRIVE_CLIENT_SECRET"],
                       scopes=["https://www.googleapis.com/auth/drive.file"])
    return build("drive", "v3", credentials=cred, cache_discovery=False)


def _find(files, parent: str, name: str, mime: str | None = None):
    q = f"'{parent}' in parents and name = '{name}' and trashed = false"
    if mime:
        q += f" and mimeType = '{mime}'"
    got = files.list(q=q, fields="files(id,name)").execute().get("files", [])
    return got[0]["id"] if got else None


def upload_files(service, paths: list[Path], parent: str, subfolder: str = SUBFOLDER, media_cls=None) -> dict:
    if media_cls is None:
        from googleapiclient.http import MediaFileUpload as media_cls  # noqa: N813
    files = service.files()
    folder = _find(files, parent, subfolder, FOLDER_MIME)
    if folder is None:
        folder = files.create(body={"name": subfolder, "mimeType": FOLDER_MIME, "parents": [parent]},
                              fields="id").execute()["id"]
    done = {}
    for p in paths:
        p = Path(p)
        media = media_cls(str(p), mimetype=mimetypes.guess_type(p.name)[0] or "text/plain", resumable=False)
        fid = _find(files, folder, p.name)
        if fid:
            files.update(fileId=fid, media_body=media).execute()
            done[p.name] = ("updated", fid)
        else:
            fid = files.create(body={"name": p.name, "parents": [folder]}, media_body=media, fields="id").execute()["id"]
            done[p.name] = ("created", fid)
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parent", required=True)
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    print(upload_files(service_from_env(), [Path(f) for f in a.files], a.parent))


if __name__ == "__main__":
    main()
