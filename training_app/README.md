# 台股 K 線決策訓練｜副線 V1.2（16 案例介面試用）

> **2026-12-21 起 App 有三頁**：「型態訓練」（本文件，程式在 `train_page.py`）、「模擬下單」（`sim_page.py`＋`sim/`）與「大盤策略」（`index_page.py`＋`board/`，網址路徑 `/index`，設計見 [`../docs/superpowers/specs/2026-12-21-index-board-design.md`](../docs/superpowers/specs/2026-12-21-index-board-design.md)），入口 `app.py` 用上方選單切換。模擬下單的設定見 [`SIM_TRADING_SETUP_ZH.md`](SIM_TRADING_SETUP_ZH.md)、設計見 [`../docs/superpowers/specs/2026-12-12-sim-trading-design.md`](../docs/superpowers/specs/2026-12-12-sim-trading-design.md)；影子掃描 workflow 會呼叫 `sim.fill_job` 補模擬下單試算表的價格（只有這一處，型態訓練仍不被任何排程使用）。

本工具是 Line-Bot/training_app/ 下的**獨立私人研究介面**。正式掃描器、LINE 推播、大型回測主線、Kronos 和原有 GitHub Actions 均不使用本程式，也不因本程式啟動。

## 訓練與驗收：四種模式

| 模式 | 第一版可用內容 | 操作方式 |
| --- | --- | --- |
| 第一階段｜成功組 | 6 張成功訓練案例 | 盲看 → 揭露複盤圖 → 下一題；無買賣按鈕／績效統計 |
| 第二階段｜失敗組 | 6 張失敗訓練案例 | 盲看 → 揭露複盤圖 → 下一題；無買賣按鈕／績效統計 |
| 第三階段｜進階組 | 前兩組合計 12 張混合訓練案例 | 盲看 → 買入／不買 → 複盤 → 下一題；獨立練習統計，不計入實戰驗收 |
| 實戰驗收｜匿名混合 | 固定保留 4 張（2 成功、2 失敗） | 盲看 → 買入／不買 → 顯示結果 → 下一題；保存決策／顯示統計 |

「進階組混合所有案例」指**所有可用訓練案例**，而非偷偷使用驗收保留集。以後增加普通、邊界、先洗盤後大漲、外觀像成功但最終失敗等類別，先加入訓練集，再另劃新資料作驗收。

現有 16 案例屬 EXPLORATORY_ONLY，8 個出場模式不等於已驗證的正式交易績效。僅 4 題的首版驗收只能測試互動，不可宣稱已證明投資能力。

## 自適應版面

- 桌機／iPad／iPhone 使用單欄圖表、頂部模式選擇器與緊湊操作區；不使用佔空間的側邊欄。
- K 線圖會依螢幕高度縮放，不裁切原始 1600×900 圖。需要細看可開「放大圖片」。
- 訓練階段只有「揭露複盤圖」和「下一題」；按下一題後才記錄已複盤，進度存 SQLite。
- 進階組及驗收模式都保存買入／不買與統計；進階組是訓練成績，實戰驗收成績獨立分開。看過結果不能再次當作全新盲測樣本。

## 本機啟動

在 repo 根目錄執行：

    python -m pip install -r training_app/requirements.txt
    python -m streamlit run training_app/app.py

若尚未設定 Drive API，下載私人案例 ZIP 放在 training_app/data/cases16.zip，或在網頁上傳。檔案名稱：

TW_V13_SideStudy_32_Charts_8Success_8Failure_E0_E3_20261116.zip

決策及進度預設保存在 training_app/data/training.sqlite3，可使用 TRAINER_DB_PATH 指定持久化位置。data/ 已被 Git 忽略。勿將授權 K 線、解答索引、服務帳號密鑰或 SQLite 提交到 GitHub。

## Google Drive 私人圖庫自動讀取（選用）

**本版可以在配置後自動讀取指定的首批 16 案例 ZIP，但不是「遍歷 Google Drive 所有案例」的正式索引服務。**

ChatGPT 中已連線的 Google Drive **不會自動授權**另一個獨立執行的 Streamlit 程式。部署時需要額外設定 Google Drive API 的唯讀授權：

1. 在自己的 GCP 專案啟用 Drive API，建立服務帳號；將私人副線研究資料夾以「檢視者」權限分享給該服務帳號的 client_email。
2. 設定 TRAINER_DRIVE_FOLDER_ID 為私人研究資料夾 ID。
3. 在私密部署環境設定 TRAINER_DRIVE_SERVICE_ACCOUNT_JSON（完整服務帳號 JSON 字串）；也可使用本機 .streamlit/secrets.toml 的同名 TOML table。絕不可把密鑰寫入程式碼、README 或 GitHub commit。
4. 程式使用 drive.readonly 權限，只下載上述**精確檔名**的 ZIP 至記憶體，並驗證 16 案例、32 張圖片、索引和 SHA256。快取一小時，避免每次換題重新下載。
5. 若無法讀取或驗證失敗，畫面會提示，可回退手動匯入。讀取不會更動 Drive 內容。

正式版每日 200 題和所有案例自動讀取，還需要建立批次 index manifest、版本、SHA、分類、題庫隔離與增量載入，避免下載過量資料或誤用未通過 QA 的圖。**這部分尚未完成。**

## R、淨報酬率與固定本金損益同步

目前 16 案例索引只有 median_net_R_8mode 等「8 種出場模式淨 R 摘要」，尚無個案的 net_return_pct 或固定本金損益資料。頁面將顯示「待主線同步」，**不可把 2R 當作 2%**。

新資料契約預留以下欄位：

- median_net_R_8mode：現有探索摘要，不能取代固定策略的 R。
- net_return_pct：主線指定同一出場策略、扣完交易成本後的淨報酬率；數值 3.25 代表 +3.25%。
- fixed_investment_twd：該筆模擬使用的固定投入本金（元）。
- fixed_investment_net_pnl_twd：主線用同一政策算出的固定本金淨損益（元）。

本金相符且主線有正式固定本金損益時，優先直接呈現該結果；如只有淨報酬率，僅提供「本金×淨報酬率/100」等比例估算，註明未檢查整張／零股、最低費、滑價等真實可成交限制。缺失欄位保留為缺失，不能從 R 自行推導。

正式驗收要先固定相同的出場 policy ID、成交單位、價格、成本、除權息和 QA，不得在看過結果後挑八模式中最有利的淨值來計分。本次沒有修改主線回測程式。

## 下一輪擴充

先完成 16 案例在桌機、iPad、iPhone 的操作與可讀性驗收，再從已核驗資料擴充到每日 200 個成功案例、另加每日 200 個失敗案例及後續多類別訓練。實戰驗收繼續獨立保留未揭露題庫，防止重覆練習被誤判為樣本外進步。


## 正式跨裝置部署：Streamlit Community Cloud

V1.2 介面已完成使用者桌機驗收，正式上線的網站可供桌機、iPad、iPhone 使用同一網址。建議部署**私人 App**，保護歷史 K 線及答案。GitHub 合併程式碼不等於線上部署成功。

1. 將 PR #154 合併至私人 Line-Bot 的 main。
2. 到 https://share.streamlit.io 使用自己的 GitHub 帳號登入、授權私人 Repo。
3. Create app → Yup, I have an app，指定 Repository = jaychung0517/Line-Bot、Branch = main、Main file path = training_app/app.py。Python 選擇受支援的穩定版，例如 3.12。
4. 設定為 Private，僅本人可以存取。平台有私人 App 數量限制，若已用滿須由本人管理。
5. Advanced settings → Secrets 設定以下私有值（示意鍵名；不含真實密鑰）：

    TRAINER_DRIVE_FOLDER_ID = "私人副線資料夾 ID"
    TRAINER_DRIVE_SERVICE_ACCOUNT_JSON = '{"type":"service_account", ...}'
    TRAINER_DATABASE_URL = "postgresql://USER:PASSWORD@HOST:PORT/DB?sslmode=require"
    TRAINER_FIXED_CAPITAL_TWD = "60000"

6. 按 Deploy，從 Streamlit 平台取得真實 streamlit.app 網址。iPhone/iPad 使用 Safari 登入後操作，無需讓本機電腦保持開機。

### 雲端權限與資料保存

- ChatGPT 的 Google Drive 連線不會自動授權獨立 Streamlit。需設定 Drive API 服務帳號，並在私人副線資料夾給該帳號檢視者權限。此階段僅自動載入既有 16 個案例的固定 ZIP。
- 跨裝置訓練紀錄應使用持久化 PostgreSQL（可採 Supabase）。建議獨立訓練專用資料庫或最小權限角色，不授予正式回測表寫入權限。程式只使用 decisions 和 practice_views 兩個資料表。
- Streamlit Community Cloud 的本機 SQLite 不保證重啟後存續；沒有 TRAINER_DATABASE_URL 時雖然可以操作，但不適合正式持久訓練。已有 PostgreSQL 連線設定卻失敗時，程式會停止，不會偷偷回退到臨時 SQLite。
- 請使用資料庫提供的 TLS / SSL 連線字串。所有金鑰只放在平台 Secrets，不要提交 GitHub、發布在公開網站、或貼進聊天。
- GitHub repo 為私人時，新建 Streamlit App 預設私人，但應在管理畫面重新檢查存取權限。
- 正式所有歷史案例動態索引、每日 200 題、增量載入仍是下一階段。不能誤認已完成。

### 驗收

同一學員代號於桌機答一題 → iPhone 檢查進度 → iPad 繼續 → 重新啟動雲端 App 再驗證進度仍存在。實際網頁必須是 Private，未授權者不能瀏覽歷史圖片或結果；訓練與實戰驗收繼續隔離。

## Google OAuth 無服務帳號金鑰方案

若 GCP 組織政策禁止產生服務帳號 JSON 金鑰，可改用 Google OAuth Desktop app 的個人離線授權。請詳閱 [Google Drive OAuth 操作教學](DRIVE_OAUTH_SETUP_ZH.md)；先於本機安全取得 Refresh Token，然後將 Client ID、Client Secret、Refresh Token 存入私人 Streamlit Secrets。授權程式只讀取指定 16 案例 ZIP、不修改主線或 Supabase。

注意：External / Testing 授權的 Refresh Token 可能在 7 天後失效，屆時要重新授權；不能把 OAuth Desktop JSON 或 Token 存在 GitHub。

## Google Drive → Supabase Private Storage（PNG-only）

為解決個人 Google OAuth Testing 七天到期，新方案由使用者自己的 Google Apps Script 定期讀取 Drive，對首批 16 案例 32 張 PNG、研究 manifest、索引逐一驗證 SHA256 後，才把 PNG 與私人 catalog 上傳 Supabase Private Storage。Streamlit 只按需讀取當前盲看／複盤圖片，原本的 PostgreSQL 訓練紀錄保留。Private Storage 設定與 Script Properties 由使用者在自己的帳號完成，**不能把後端 Secret Key 提交 GitHub**。

完整手冊：[PRIVATE_GALLERY_STORAGE_ZH.md](PRIVATE_GALLERY_STORAGE_ZH.md)。程式與測試：private_storage_source.py、apps_script/Code.gs、tests/test_private_storage.py。未設定 Private Storage 前，既有 Google OAuth／手動 ZIP 仍可使用。首批驗收通過後才建議移除七天到期 OAuth；更多合格批次仍須獨立擴充同步器。

## 目前啟用：第一階段成功組（2026-11-18）

已封存首批 16 案例，並從最初 497 個成功候選經原始日 K、風控與期段驗證，安全產出新增 **320 題成功訓練案例**（200 原批＋120 額外），共 640 張 PNG。加上首批 6 題成功訓練，預計上線後共 326 題。

**只發布第一階段成功組**；Google Drive 中另外封存的失敗／匿名驗收 ZIP 不會被這次 Apps Script 上傳。先練習幾天，1R～2R 案例與第二階段另經使用者明確確認才加入。現有 UI 透過 `TRAINER_RELEASE_PHASE` 預設 `stage1`，如將來明確同意可設 `all` 開放原有四模式，但不可把已曝光歷史題當成新樣本外。

請使用 [第一階段 320 題繁體中文操作教學](STAGE1_SUCCESS_320_README_ZH.md)；Apps Script 僅需新增獨立 `NextRound.gs`（現有 `Code.gs` 不動）。使用者 Google Apps Script 與 Supabase Private Storage 的金鑰與資料均不放進 GitHub。

## 第一階段｜手動開始隨機 200 題（2026-11-20）

新增「開始新一輪｜隨機 X 題」與「更新題庫」兩個按鈕。X = min(200, Supabase 已發布的成功 TRAIN 題數)；即使原本 6 題已全部看完，也能重新開始，不清除 PostgreSQL 舊版練習紀錄。每輪隨機排序、優先未看過題目，完成狀態跨裝置保存。只有在新的 320 題真正同步到 Supabase 後，才會提供 200 題抽樣，而不是從 Google Drive ZIP 直接跳過 SHA/QA 限制。完整操作教學：[MANUAL_RANDOM_200_ZH.md](MANUAL_RANDOM_200_ZH.md)。
