# Google Drive OAuth 設定｜副線 K 線訓練

本頁適用於 Google Cloud 組織政策禁止建立服務帳號金鑰、但已下載 **OAuth Desktop app** JSON 的情況。不需要解除該安全政策，也不需要改動已成功連接的 Supabase。

## 1｜檢查已完成的 Google Auth Platform

1. 目標對象選 External，測試使用者包含擁有私人圖庫的本人 Google 帳號。
2. 在「資料存取權」頁面向下捲動，於**受限制範圍**確認已保存 https://www.googleapis.com/auth/drive.readonly 。只打勾但沒按「更新」不算完成。
3. 在「用戶端」確定已建立 **Desktop app**，並下載 OAuth Desktop JSON（不是服務帳號 JSON）。
4. Google Drive API 已在同一 GCP 專案啟用。

注意：readonly Scope 可以讀取該 Google 帳號可存取的所有 Drive 檔案；程式本身只查指定私人資料夾和固定 ZIP 檔名。不可將 OAuth 私密憑證交給他人。

## 2｜Windows 本機取得 Refresh Token

先在你的 Line-Bot 專案根目錄執行：

    git fetch origin feature/training-drive-oauth-user-20261116
    git switch feature/training-drive-oauth-user-20261116
    python -m pip install -r training_app/requirements.txt

然後使用你已下載的 OAuth Desktop JSON（替換範例路徑）：

    python training_app/authorize_drive_oauth.py "C:\Users\你的帳號\Downloads\client_secret_XXXX.json"

瀏覽器會開啟 Google 登入與授權頁。選擇持有私人圖庫的 Google 帳號，授權 Google Drive 唯讀存取。完成後程式將在本機產生：

    training_app/data/google_oauth_private.json

此檔包含 client_id、client_secret、refresh_token。它在 Git 忽略的 data/ 下，**不可提交 GitHub、不可貼到聊天或截圖、不可上傳 Google Drive 公開資料夾**。腳本不會把 Token 印到終端畫面。

若日後重新授權，可以在相同命令後加 --replace 覆蓋本機私密檔，並且必須再次更新 Streamlit Secrets。

## 3｜填入 Streamlit Secrets

Streamlit My apps → 私人 Line-Bot / training_app/app.py → Settings → Secrets。

保留已經成功運作的 TRAINER_DATABASE_URL 和 TRAINER_FIXED_CAPITAL_TWD，新增下列 TOML 欄位（示意佔位文字，務必從剛產生的本機 JSON 填入真實值）：

    TRAINER_DRIVE_FOLDER_ID = "1aJCoY5LI-fZOZNynam3z45R6TBKJzVHw"
    TRAINER_DRIVE_OAUTH_CLIENT_ID = "從本機 JSON 複製 client_id"
    TRAINER_DRIVE_OAUTH_CLIENT_SECRET = "從本機 JSON 複製 client_secret"
    TRAINER_DRIVE_OAUTH_REFRESH_TOKEN = "從本機 JSON 複製 refresh_token"

刪除任何舊的、假值或無效的 TRAINER_DRIVE_SERVICE_ACCOUNT_JSON。此方案在 Windows 本機完成 Desktop OAuth，因此**不需要替 Streamlit 建立 OAuth callback URL**。

Save 後重新載入 App。若程式已部署且取得圖片成功，進度列旁會顯示：

    私人 Google Drive（OAuth 唯讀，快取一小時）

此時不須手動上傳 ZIP；訓練仍照常保存到 Supabase。若讀取失敗，會保留手動 ZIP 備援功能。

## 4｜七天測試模式期限與安全

Google OAuth 外部 / Testing 在使用超出登入基本範圍的 Google Drive 權限時，授權通常 **7 天**到期，包含 Refresh Token。先用 Testing 完成連線驗收；若在七天後失效，重新執行本機授權腳本並更新 Secrets。

若未來切至 In production，Google 對未驗證/受限制 Drive Scope 可能顯示警告、限制使用者或要求審核。**不要假設切換就自動永遠有效**，也不要因此公開私人 K 線圖庫或關閉 GCP 組織金鑰安全政策。

目前程式只讀取檔名：

    TW_V13_SideStudy_32_Charts_8Success_8Failure_E0_E3_20261116.zip

所有歷史案例的批次索引和每日 200 題仍尚未完成，請勿誤認自動同步所有圖庫。授權資訊僅放私人 Streamlit Secrets；若已完成複製，建議移除本機輸出的敏感 JSON 副本。

## 5｜常見問題

- Google 拒絕登入：確認 External、測試使用者、受限制的 readonly Scope 和 Desktop OAuth 用戶端設定。
- 無 refresh_token：使用腳本重新授權（它會要求 offline access 和 consent）。
- invalid_grant：Testing 7 天或使用者撤銷授權可能造成失效；重新授權並更新 Secrets。
- 找不到案例：確認資料夾 ID、Google 登入帳號及指定 ZIP 檔名。
- Streamlit 仍顯示匯入欄：確認新版 OAuth 程式是否已合併 main、以及 Drive Secrets 是否完整。
- 不可改動 Supabase 原本已正常使用的資料庫連線和 RLS 設定。

此功能在獨立 GitHub PR 開發，不影響正式選股掃描器、主線回測、LINE、Kronos 或 GitHub Actions。
