"""Google Drive 備份／還原（沿用 repo 既有 OAuth：drive.file 權限，只能存取本 app 建立的資料夾）。

資料夾：TW_VOLUME_GDRIVE_FOLDER_ID／基本面估值回測／
  fvb_raw_<資料終點>.tar     原始資料（data/raw、manifest.csv、state）
  fvb_panel_<資料終點>.tar   精簡面板
同名檔案就地更新。上傳後以 Drive 回傳的 md5Checksum 與本地 MD5 比對。

  python -m research.fundamental_valuation_backtest.src.drive backup  --data DIR --parent FOLDER_ID
  python -m research.fundamental_valuation_backtest.src.drive restore --data DIR --parent FOLDER_ID
憑證只從環境變數讀取（TW_VOLUME_GDRIVE_CLIENT_ID／CLIENT_SECRET／REFRESH_TOKEN），不寫入任何檔案或 log。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tarfile
from pathlib import Path

from .fetch import load_config

SUBFOLDER = "基本面估值回測"
FOLDER_MIME = "application/vnd.google-apps.folder"


def md5(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    cred = Credentials(None, refresh_token=os.environ["TW_VOLUME_GDRIVE_REFRESH_TOKEN"],
                       token_uri="https://oauth2.googleapis.com/token",
                       client_id=os.environ["TW_VOLUME_GDRIVE_CLIENT_ID"],
                       client_secret=os.environ["TW_VOLUME_GDRIVE_CLIENT_SECRET"],
                       scopes=["https://www.googleapis.com/auth/drive.file"])
    return build("drive", "v3", credentials=cred, cache_discovery=False)


def _find(files, parent, name, mime=None):
    q = f"'{parent}' in parents and name = '{name}' and trashed = false"
    if mime:
        q += f" and mimeType = '{mime}'"
    got = files.list(q=q, fields="files(id,name,md5Checksum,size)").execute().get("files", [])
    return got[0] if got else None


def folder(files, parent):
    f = _find(files, parent, SUBFOLDER, FOLDER_MIME)
    if f:
        return f["id"]
    return files.create(body={"name": SUBFOLDER, "mimeType": FOLDER_MIME, "parents": [parent]},
                        fields="id").execute()["id"]


def names(cfg):
    end = cfg["fetch"]["end_date"]
    return f"fvb_raw_{end}.tar", f"fvb_panel_{end}.tar"


def make_tar(out: Path, base: Path, members: list[str]) -> Path:
    with tarfile.open(out, "w") as t:
        for m in members:
            if (base / m).exists():
                t.add(base / m, arcname=m)
    return out


def upload(svc, path: Path, parent: str, mimetype: str = "application/x-tar") -> dict:
    from googleapiclient.http import MediaFileUpload
    files = svc.files()
    fid = folder(files, parent)
    media = MediaFileUpload(str(path), mimetype=mimetype, resumable=True, chunksize=32 << 20)
    old = _find(files, fid, path.name)
    req = files.update(fileId=old["id"], media_body=media, fields="id,md5Checksum,size") if old else \
        files.create(body={"name": path.name, "parents": [fid]}, media_body=media, fields="id,md5Checksum,size")
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    local = md5(path)
    ok = resp.get("md5Checksum") == local
    return {"file": path.name, "id": resp["id"], "bytes": int(resp.get("size", 0)), "md5_local": local,
            "md5_drive": resp.get("md5Checksum"), "verified": ok}


def download(svc, name: str, parent: str, dest: Path) -> dict | None:
    from googleapiclient.http import MediaIoBaseDownload
    files = svc.files()
    fid = folder(files, parent)
    f = _find(files, fid, name)
    if not f:
        return None
    with dest.open("wb") as fh:
        dl = MediaIoBaseDownload(fh, files.get_media(fileId=f["id"]), chunksize=32 << 20)
        done = False
        while not done:
            _, done = dl.next_chunk()
    return {"file": name, "verified": md5(dest) == f.get("md5Checksum")}


def backup(data: Path, parent: str, cfg: dict) -> list[dict]:
    st = data / "state" / "fetch_status_full.json"
    if not st.is_file() or not json.loads(st.read_text()).get("complete"):
        print("抓取尚未完成，不備份")
        return []
    st2 = data / "state" / "fetch_status_phase2.json"          # 第二階段開始後，抓完才備份（避免半成品覆蓋）
    if st2.is_file() and not json.loads(st2.read_text()).get("complete"):
        print("第二階段（法人／融資）尚未完成，不備份")
        return []
    raw_name, panel_name = names(cfg)
    svc = service()
    out = []
    raw = make_tar(data / raw_name, data, ["raw", "manifest.csv", "state"])
    out.append(upload(svc, raw, parent))
    raw.unlink()
    if (data / "panel").is_dir():
        pan = make_tar(data / panel_name, data, ["panel"])
        out.append(upload(svc, pan, parent))
        pan.unlink()
    (data / "state" / "drive_backup.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for r in out:
        print(f"{r['file']}: {r['bytes'] / 1e6:.1f} MB  MD5 {'一致' if r['verified'] else '不一致！'}")
    if not all(r["verified"] for r in out):
        sys.exit(1)
    return out


def restore(data: Path, parent: str, cfg: dict) -> bool:
    raw_name, _ = names(cfg)
    data.mkdir(parents=True, exist_ok=True)
    tmp = data / raw_name
    r = download(service(), raw_name, parent, tmp)
    if not r:
        print("Drive 上沒有備份，從頭抓")
        return False
    if not r["verified"]:
        tmp.unlink()
        print("Drive 備份 MD5 不一致，不使用")
        return False
    with tarfile.open(tmp) as t:
        t.extractall(data, filter="data")
    tmp.unlink()
    print(f"已從 Drive 還原 {raw_name}")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["backup", "restore", "upload"])
    ap.add_argument("--data", default=None)
    ap.add_argument("--file", action="append", default=[], help="upload：要上傳的檔案（可多個）")
    ap.add_argument("--parent", required=True)
    a = ap.parse_args()
    if not a.parent or not os.environ.get("TW_VOLUME_GDRIVE_REFRESH_TOKEN"):
        print("未設定 Drive 憑證或資料夾，略過")
        return
    if a.cmd == "upload":                      # 報告等單一檔案（同名則更新），MD5 核對
        svc = service()
        res = [upload(svc, Path(f), a.parent, "application/pdf" if f.endswith(".pdf") else "text/plain")
               for f in a.file]
        for r in res:
            print(f"{r['file']}: {r['bytes'] / 1e6:.2f} MB  MD5 {'一致' if r['verified'] else '不一致！'}")
        if not all(r["verified"] for r in res):
            sys.exit(1)
        return
    cfg = load_config()
    (backup if a.cmd == "backup" else restore)(Path(a.data), a.parent, cfg)


if __name__ == "__main__":
    main()
