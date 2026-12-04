"""影子掃描：把 CSV 與成績單上傳到 Drive（OAuth drive.file，只能存取本 app 建立的資料夾）。

在 TW_VOLUME_GDRIVE_FOLDER_ID（app 建立的研究資料夾）底下建立／重用子資料夾「V2_影子掃描」，同名檔案就地更新（Drive 保留版本）。
用法：
  python -m research_v2.shadow.drive --parent FOLDER_ID FILE [FILE ...]          上傳檔案
  python -m research_v2.shadow.drive --parent FOLDER_ID --watchlist OUT.csv       讀「我的觀察清單」（沒有就建立）
  python -m research_v2.shadow.drive --parent FOLDER_ID --pdf REPORT.html NAME    HTML 轉 PDF 存到「週報」
"""
import argparse
import io
import json
import mimetypes
import os
from pathlib import Path

SUBFOLDER = "V2_影子掃描"
FOLDER_MIME = "application/vnd.google-apps.folder"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
DOC_MIME = "application/vnd.google-apps.document"
WATCHLIST = "我的觀察清單"
WATCH_HEADER = "日期,代碼,型態／理由,備註\n"
REPORT_FOLDER = "週報"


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


def ensure_folder(files, parent: str, name: str) -> str:
    fid = _find(files, parent, name, FOLDER_MIME)
    if fid is None:
        fid = files.create(body={"name": name, "mimeType": FOLDER_MIME, "parents": [parent]}, fields="id").execute()["id"]
    return fid


def _bytes_media(data: bytes, mime: str):
    from googleapiclient.http import MediaIoBaseUpload
    return MediaIoBaseUpload(io.BytesIO(data), mimetype=mime, resumable=False)


def ensure_watchlist(service, parent: str, media=_bytes_media) -> dict:
    """在 V2_影子掃描 找「我的觀察清單」試算表；沒有就用表頭 CSV 建立（Drive 會轉成 Google 試算表）。"""
    files = service.files()
    folder = ensure_folder(files, parent, SUBFOLDER)
    got = files.list(q=f"'{folder}' in parents and name = '{WATCHLIST}' and mimeType = '{SHEET_MIME}' and trashed = false",
                     fields="files(id,webViewLink)").execute().get("files", [])
    if got:
        return {"id": got[0]["id"], "link": got[0].get("webViewLink", ""), "created": False}
    f = files.create(body={"name": WATCHLIST, "mimeType": SHEET_MIME, "parents": [folder]},
                     media_body=media(WATCH_HEADER.encode("utf-8"), "text/csv"), fields="id,webViewLink").execute()
    return {"id": f["id"], "link": f.get("webViewLink", ""), "created": True}


def export_csv(service, fid: str) -> str:
    data = service.files().export(fileId=fid, mimeType="text/csv").execute()
    return data.decode("utf-8") if isinstance(data, bytes) else str(data)


def upload_pdf(service, pdf: bytes, parent: str, name: str, media=_bytes_media) -> str:
    """PDF 存到 V2_影子掃描／週報（同名就地更新），回傳連結。"""
    files = service.files()
    folder = ensure_folder(files, ensure_folder(files, parent, SUBFOLDER), REPORT_FOLDER)
    fid = _find(files, folder, name)
    if fid:
        f = files.update(fileId=fid, media_body=media(pdf, "application/pdf"), fields="id,webViewLink").execute()
    else:
        f = files.create(body={"name": name, "parents": [folder]}, media_body=media(pdf, "application/pdf"),
                         fields="id,webViewLink").execute()
    return f.get("webViewLink") or f"https://drive.google.com/file/d/{f['id']}/view"


def html_to_pdf(service, html: str, parent: str, name: str, media=_bytes_media) -> str:
    """HTML 先轉成暫存 Google 文件，再匯出 PDF 存到 V2_影子掃描／週報（同名就地更新），刪掉暫存文件，回傳 PDF 連結。"""
    files = service.files()
    folder = ensure_folder(files, ensure_folder(files, parent, SUBFOLDER), REPORT_FOLDER)
    doc = files.create(body={"name": f"_tmp_{name}", "mimeType": DOC_MIME, "parents": [folder]},
                       media_body=media(html.encode("utf-8"), "text/html"), fields="id").execute()["id"]
    try:
        pdf = files.export(fileId=doc, mimeType="application/pdf").execute()
    finally:
        files.delete(fileId=doc).execute()
    return upload_pdf(service, pdf, parent, name, media)


def upload_files(service, paths: list[Path], parent: str, subfolder: str = SUBFOLDER, media_cls=None) -> dict:
    if media_cls is None:
        from googleapiclient.http import MediaFileUpload as media_cls  # noqa: N813
    files = service.files()
    folder = ensure_folder(files, parent, subfolder)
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
    ap.add_argument("--watchlist", help="把觀察清單匯出成這個 CSV；旁邊另存 .json（連結、是否剛建立）")
    ap.add_argument("--pdf", nargs=2, metavar=("HTML", "NAME"), help="HTML 轉 PDF；連結印出並寫到 HTML 旁的 .link")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    svc = service_from_env()
    if a.watchlist:
        info = ensure_watchlist(svc, a.parent)
        out = Path(a.watchlist)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(export_csv(svc, info["id"]), encoding="utf-8")
        out.with_suffix(".json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        print("觀察清單：", info)
    if a.pdf:
        html, name = a.pdf
        link = html_to_pdf(svc, Path(html).read_text(encoding="utf-8"), a.parent, name)
        Path(html).with_suffix(".link").write_text(link, encoding="utf-8")
        print("週報 PDF：", link)
    if a.files:
        print(upload_files(svc, [Path(f) for f in a.files], a.parent))


if __name__ == "__main__":
    main()
