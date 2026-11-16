"""One-time local Google Drive OAuth authorization for the private training site.

Usage:
    python training_app/authorize_drive_oauth.py "C:\path\to\client_secret_....json"

Run this on your OWN computer only. Never run it on GitHub Actions or put the
downloaded OAuth JSON / output token file in the repository.
"""
import argparse
import json
import os
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
OUTPUT = Path(__file__).resolve().parent / "data" / "google_oauth_private.json"


def save_private_json(path, payload, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if replace else os.O_EXCL)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(
        description="只在本機取得 Google Drive 唯讀授權，不顯示任何 Token")
    parser.add_argument("client_file", type=Path,
                        help="Google OAuth Desktop 用戶端下載的原始 JSON")
    parser.add_argument("--replace", action="store_true",
                        help="僅在舊授權失效、需要重新授權時覆蓋本機私密檔案")
    args = parser.parse_args()

    if OUTPUT.exists() and not args.replace:
        raise SystemExit("本機授權檔已存在；若要更新，請先備份並使用 --replace。")

    try:
        client = json.loads(args.client_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit("無法讀取 OAuth Desktop JSON；請檢查檔案路徑。") from exc
    if "installed" not in client:
        raise SystemExit("必須使用 OAuth Desktop app 的 JSON，不是服務帳號或 Web client JSON。")

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_config(client, SCOPES)
    credentials = flow.run_local_server(
        port=0,
        host="localhost",
        open_browser=True,
        access_type="offline",
        prompt="consent",
        authorization_prompt_message="請在瀏覽器完成 Google Drive 唯讀授權：{url}",
        success_message="Google OAuth 已授權；你可以關閉這個頁面。",
    )
    if not credentials.refresh_token:
        raise SystemExit("未收到 refresh_token；請確保選擇允許授權並重試。")

    payload = {
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "refresh_token": credentials.refresh_token,
    }
    save_private_json(OUTPUT, payload, replace=args.replace)
    print("已在本機安全寫入 Google OAuth 憑證。")
    print("請打開 training_app/data/google_oauth_private.json，僅將三個欄位複製到私人 Streamlit Secrets。")
    print("不要上傳這個檔案或分享其中內容；設定成功後可以安全刪除本機輸出憑證副本。")
    print("若 Google OAuth 仍是 External / Testing，約 7 天後須重新授權。")


if __name__ == "__main__":
    main()
