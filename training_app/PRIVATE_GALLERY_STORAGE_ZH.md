# 私人 K 線圖庫同步：Google Drive → Apps Script → Supabase Storage → Streamlit

這是**先用 16 題上線驗證**的操作手冊。現有 Streamlit V1.2、Supabase PostgreSQL decisions/practice_views、正式選股掃描器、主線回測、LINE、Kronos 均不改變。

## 容量與來源

- Google Drive 原始首批 16 題 ZIP：11,772,692 bytes；其中 32 張 PNG 合計 5,939,613 bytes。
- Supabase Storage 只保留 PNG 與必要的私人索引，不保留重複的 PDF；單一案例兩張圖平均 371 KB。
- Free 專案 Storage 約 1 GB；同步器的主動圖庫預算 800 MB，目標將來可留約 2,000 題，並非容量保證。
- **目前 Apps Script 只同步已驗收的 16 題**；多批次 catalog／按需載圖的 Streamlit 基礎已做，但要擴充數百題，必須等新的合格研究批次，再延伸同步腳本。

## 步驟 1：建立私有 Bucket

進入 https://supabase.com/dashboard → kline-training → Storage → New bucket。

- Bucket name：kline-gallery-private
- Public bucket：**Off（Private）**，不要開啟。
- 如有 MIME 限制，允許 image/png 和 application/json；單檔上限可設 3 MB。
- 不需要修改既有 PostgreSQL 或重新執行原本的 SQL。

## 步驟 2：取得專案 URL 與後端 Secret Key

在 Supabase 的 Project Settings → API Keys 取得或建立新的後端 Secret Key（建議 sb_secret_ 格式），以及 Project URL，類似：

    https://PROJECT_REF.supabase.co

這個 URL 不是 PostgreSQL 連線字串。**後端 Secret Key 有高權限**，不能使用 sb_publishable_ 或 anon key，也不能貼在 GitHub、聊天、截圖或公開網站。只存放在 Apps Script Script Properties 及 Streamlit Secrets。

## 步驟 3：建立 Google Apps Script

使用有權讀取研究圖庫的 Google 帳號開啟 https://script.google.com/home/projects/create。

1. 建立私人 Apps Script 專案：Kline Private Gallery Sync。
2. 打開 GitHub 內的 training_app/apps_script/Code.gs，複製完整內容，貼到 Apps Script 的 Code.gs，並按儲存。
3. 左側「專案設定」齒輪 →「指令碼屬性（Script properties）」新增三項：

| 屬性名稱 | 設定值 |
| --- | --- |
| SOURCE_FOLDER_ID | 1aJCoY5LI-fZOZNynam3z45R6TBKJzVHw |
| SUPABASE_URL | https://PROJECT_REF.supabase.co |
| SUPABASE_SECRET_KEY | 私有 Supabase 後端 Secret Key |

**不要部署 Apps Script 為公開 Web App**。這段程式只由你自己授權使用 Google Drive 與 UrlFetchApp；不依賴 Streamlit 七天到期的 Google OAuth Refresh Token，也不需建立 GCP 服務帳號金鑰。

## 步驟 4：先做來源驗證，不上傳

在 Apps Script 的函式下拉選單選擇 validatePilotOnly，按 Run。首次會出現 Google 授權要求，請確認是自己控制的專案與唯讀圖庫用途。

成功的執行記錄應包含：

    來源 QA 成功：16 案例、32 張 PNG、5939613 bytes；尚未上傳任何檔案

如果這一步失敗，先停下檢查來源，不要以未驗收的圖片湊數。

## 步驟 5：分批上傳

選擇 syncPilot16 並按 Run。每次上傳最多 8 張 PNG，依序會得到 8/32、16/32、24/32、32/32。**只有 32 張全部驗證上傳完成，才會發佈 manifest.json 和 catalog.json**，確保不會讓網頁看到半套資料。

若希望自動執行四次，可另外先執行 installPilotTrigger，會每 15 分鐘同步一次，完成後自動刪除該臨時排程。失敗時維持成功游標，不會修改來源；檢查 Apps Script 的 Execution log，不要將任何 Secret Key 貼出來。

到 Supabase → Storage → kline-gallery-private，確認：

- packs/pilot16-20261116/blind 有 16 張 PNG
- packs/pilot16-20261116/reveal 有 16 張 PNG
- packs/pilot16-20261116/manifest.json 與 catalog.json 都存在
- Bucket 仍為 Private

## 步驟 6：設定 Streamlit Secrets

回到私人 Streamlit App line-bot / training_app/app.py 的 Settings → Secrets，**原本成功的 TRAINER_DATABASE_URL 與 TRAINER_FIXED_CAPITAL_TWD 要保留**。新增：

    TRAINER_SUPABASE_URL = "https://PROJECT_REF.supabase.co"
    TRAINER_STORAGE_SECRET_KEY = "真正的 sb_secret_ 私密金鑰"
    TRAINER_STORAGE_BUCKET = "kline-gallery-private"

換成自己的真實值後儲存並重新啟動 Streamlit。

成功時進度列會顯示：

    Supabase 私有圖庫（PNG 按需載入）

網頁會從私人 Storage 驗證 catalog 與批次 manifest，僅下載目前畫面的盲看或複盤 PNG，驗證 SHA256 後顯示。原本的 16 題會沿用相同 dataset_sha 與匿名 ID，既有 PostgreSQL 進度不重設。

**先保留原本的 Google Drive OAuth Secrets 作備援**，直到新來源在桌機、iPad、iPhone 測試成功；成功後可移除 TRAINER_DRIVE_OAUTH_CLIENT_ID、TRAINER_DRIVE_OAUTH_CLIENT_SECRET、TRAINER_DRIVE_OAUTH_REFRESH_TOKEN 與 TRAINER_DRIVE_FOLDER_ID，解除依賴每 7 天到期的 OAuth 測試授權。

## 驗收與安全

- 同一學員代號在桌機完成一題，iPhone/iPad 能看到相同進度。
- 盲看時看不到複盤答案；進階組與實戰驗收的紀錄互相隔離。
- Storage 仍為 Private，未登入或持有公開金鑰者不能直接下載圖片。
- 若 catalog 尚未發布，Streamlit 可回退原本 Google OAuth 或手動 ZIP。若單張圖 SHA256 不合，則拒絕顯示，不會盲目跳過驗證。
- Secret Key 外洩時請立刻輪換，並更新 Apps Script 與 Streamlit 兩端。不要修改主線資料表或掃描器。
- 接近 800 MB 時先人工規劃批次封存，**本程式不會自行刪除**任何研究資料。

## 擴充數百題的條件

此版 Streamlit 已支援多批目錄、案例類別、固定 TRAIN/VALIDATION 保留組、逐張圖片下載、檢查不同批次股票／日期重複，以及淨 R、淨報酬率、投入金額損益的既有欄位。下一階段需要由已驗收的研究資料產生正式新批次，然後擴充 Apps Script 上傳器；**目前仍只有 16 題，不能宣稱已經完成 200/400 題圖庫**。重複練習同一批已存在題目不會增加 Storage 用量。
