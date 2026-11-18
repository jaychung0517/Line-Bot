# 台股 K 線副線｜新一輪 440 個案例（2026-11-18）

本批為 EXPLORATORY_ONLY 私人訓練資料，不是已驗證的正式交易績效。正式掃描器、LINE、Kronos、主線回測、舊有 Supabase PostgreSQL 訓練紀錄完全不變。

## 原始資料與 QA

- 從 GitHub Actions 私人保留的四個 FinMind 原始日 K 封存（共 1,916 股票代碼）及私人研究的八種出場模式衍生結果，離線選樣，**沒有額外大量呼叫 FinMind 或官方行情 API**。
- 初始成功候選 497、失敗候選 9,452。核對原始 raw JSON SHA256、OHLC、T−80～T+40、風險距離及出場完整性後，合格成功 460、失敗 8,988。
- 訓練標籤使用已完成的 E0/E1/E2/E3 × EMA5/EMA10 八模式淨 R 中位數；為避免極小 R0 與離群值，入選成功組限制 2～8R，失敗組 -2～0R（不含 0），初始風險 ≥1%。
- 使用固定抽樣種子 kline-20261118-sourceqa-v1；成功／失敗訓練各 200 題，年份分布為 2023 年 35、2024 年 65、2025 年 70、2026 年 30。失敗對照依年份、爆量倍率、EMA20 位置及初始風險相近配對。
- 獨立保留 2026 年 20 成功＋20 失敗匿名題；所有 440 題互不重複股票，且與原本 16 題股票完全不重複。**這是歷史資料保留組，不是前瞻真樣本外。**
- 已完成九個批次 ZIP 的 CRC、880 張 PNG 原始 SHA256、索引 SHA、圖片數量及跨批 ID/股票去重驗證。總 PNG 153,847,498 bytes，ZIP 約 146,045,869 bytes。兩張圖片分別為盲看 T−80～T、揭露 T−80～T+40，固定 1600×900 暗色版型。
- 不提供虛構的淨報酬率％或固定本金損益元；這些欄位等待主線同一個正式出場政策驗證後再同步。

## 私有封存位置

全部九個 ZIP 和繁體中文 QA 備忘錄已放在本人私人 Google Drive：

https://drive.google.com/drive/folders/17wokjKVl6kLqR9ONG1cLZ6VeAZUe8icI

成功組：qa20261118-success-01.zip 至 -04.zip，各 50 題。
失敗組：qa20261118-failure-01.zip 至 -04.zip，各 50 題。
新驗收：qa20261118-holdout-01.zip，40 題。

不要把這些包含結果索引的 ZIP 發布在公開 GitHub、網站或可下載的公開 Storage。

## 部署前的 Apps Script 驗證

目前 V1.2 網站和原本 16 題仍可繼續使用。新圖庫資料已封存，但**尚未發布至 Supabase Storage**；需要在自己的 Apps Script 設定新增一個獨立檔案。

1. 進入現有私人 Google Apps Script 專案 Kline Private Gallery Sync，左側「檔案」旁按 +，新增 Script，命名 NextRound。
2. 將 GitHub 本分支的 training_app/apps_script/NextRound.gs 完整複製貼入第二個檔案並儲存，不要覆蓋目前已正常運作的 Code.gs。
3. 「專案設定 → 指令碼屬性」新增 NEW_ROUND_FOLDER_ID，值為 17wokjKVl6kLqR9ONG1cLZ6VeAZUe8icI。原有 SOURCE_FOLDER_ID、SUPABASE_URL、SUPABASE_SECRET_KEY 保留。
4. 先選 validateNextRoundOnly 並按 Run。必須看到 **440 案例、880 圖片、來源 QA 通過，尚未上傳**；若失敗，不要跳過驗證。
5. QA 全通過後，手動執行 syncNextRound（每次最多 16 張）；或執行 installNextRoundTrigger，由 Apps Script 每 15 分鐘續傳、發布完九批會自動移除新觸發器。過程勿啟用公開 Bucket。
6. 每一批最後才發布 manifest.json 和 catalog.json；在 catalog 加入該批前，Streamlit 不會讀到半套圖片。出錯時保留上一個批次和原本 16 題。
7. 全部發布後，原本 Storage Private Bucket 不變、Streamlit Secrets 不用更改。最慢約 30 分鐘後 catalog 快取更新，或重新啟動 App。

預期新題庫題數：成功組 206（原本 6＋新增 200）、失敗組 206、進階組 412、實戰驗收 44（其中原本 4 題為已曝光的操作測試，新增 40 題才是這一輪未曝光的保留題）。

## 研究與使用限制

- 八模式中位 R 是探索性事後結果，並非正式策略成交後的淨獲利，也不能轉成百分比或固定投入現金損益。
- 普通股歷史 PIT、除權息及特殊公司行動仍有缺口，保留 EXPLORATORY_ONLY，不當成主線正式驗證過的正期望組合。
- 200 成功／200 失敗是人為平衡樣本，驗收中的買入成功率不是自然掃描器的實際基率校正後 PPV。
- 各模式對同一案例目前只記一次；等批次上線後再建立訓練輪次功能，讓你能重做題目但保留歷史決策紀錄。
- 本 PR 僅新增新圖庫 Apps Script、文件與對應語法檢查，沒有改正式掃描器、既有 GitHub Actions 研究排程或 Streamlit 功能。
