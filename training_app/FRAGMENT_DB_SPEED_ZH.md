# 台股 K 線決策訓練｜第二輪速度優化（2026-11-21）

## 背景

第一輪預載複盤／下一題 PNG 後，使用者在 iPad／電腦仍感覺每次切換約 3 秒。此版優先減少「整頁重新執行」及 PostgreSQL 每次重新 TCP/TLS 連線，保留 Supabase Private Storage 326 題、每輪最多 200 題和跨裝置學習紀錄。

## 本次修改

- `training_app/app.py` 使用 Streamlit 官方穩定的 `@st.fragment` 將題目、進度、複盤、下一題控制集中在可局部重新執行的區域。模式、學員、放大圖片等上方控件仍留在主程式；切換模式等會正常整頁重新執行，避免殘留舊題。
- 第一階段 `揭露複盤圖` 改用 `on_click` 先在伺服器端設置 reveal 狀態；`下一題` 的回呼先對 PostgreSQL 寫入該輪已完成標記，再讓 fragment 自動重新顯示下一張盲看，不再額外呼叫一次 `st.rerun()`。
- 新增 `psycopg_pool`，利用 `@st.cache_resource` 維持小型 PostgreSQL 連線池（min_size=0，max_size=3）。用完交易後正確 commit／rollback、歸還池內連線，避免每次按按鈕都重新建立 TLS 連線。
- 原本的 `RecordStore` 同時支援池化與直接連線：本機 SQLite 測試維持原樣；沒有偷偷切換至不持久的 SQLite。
- 既有安全預載和有界記憶體快取保留：複盤 PNG 仍只在使用者按「揭露」之後傳送到瀏覽器，圖片 SHA256 和 Private Bucket 未更動。
- 新增離線測試：池的借還與異常回滾、沒有 Postgres DDL／SQLite 回退、Fragment 結構、單次點擊不用第二次整頁重跑、仍不提前暴露答案圖。

## 部署與回退

- PR 的 GitHub Actions `Training Gallery Checks` 全綠後才合併到 main。Streamlit Cloud 載入新版本後，不用改 Supabase SQL／API／OAuth、Google Apps Script 或重建題庫。
- 如發現 PostgreSQL 連線池相容問題，可在 **Streamlit Secrets** 暫加 `TRAINER_DB_POOL_ENABLED = "false"`，讓資料庫退回原本直接連線方式（仍然是 PostgreSQL，不會改 SQLite），再 Reboot App。
- 如要排查圖片瓶頸，可使用 `TRAINER_PERF_DIAGNOSTICS = "true"`；新版會顯示 PostgreSQL 讀取毫秒與圖片伺服器端取得毫秒，**都不等於端到端畫面完成時間**。
- `TRAINER_PREFETCH_ENABLED = "false"` 仍是第一輪預載的原有緊急停用開關。
- 若遇意外 UI 問題，使用 GitHub 將此 PR 的獨立 commit revert，即恢復全頁 rerun，資料庫資料與圖庫仍原樣保留。

## 驗收

1. Streamlit [私人訓練 App](https://jay-training-app.streamlit.app/) 重新整理；確定 326 題、原本輪次進度與成功組隔離均正常。
2. 已顯示盲看圖時，等幾秒讓伺服器預載，再按「揭露複盤圖」；按「下一題」應只局部更新訓練圖表，不必重繪頁面上方設定區。
3. 在 iPad 或電腦各測至少 10 次揭露／下一題，與更新前約 3 秒比較，回報實測中位數／極端等待。**目前僅驗證程式，沒有使用者私人 App 的端到端量測，因此不能保證小於 1 秒。**
4. 在同一學員代號完成一題後，在另一裝置重新整理；確認進度同步、未答案例不跳題、歷史紀錄不消失。
5. 按「更新題庫」與「開始新一輪」，仍應進行完整頁面更新；若在檢查過程中切換學員、模式或放大圖，不能交叉顯示舊的複盤圖。
6. 若速度仍不理想，先開啟伺服器端診斷，區分 DB／圖片取得與 Streamlit 前端傳輸；之後才評估減少 PNG 大小或更完整的前後端計時。

## 範圍

本次只改 training_app 下的 Streamlit 及資料庫連線程式、相依套件與離線測試。**沒有**修改已存在的訓練記錄、原始圖片、Google Apps Script 同步觸發器、Supabase RLS、主線大型回測、正式掃描器、LINE 或 Kronos。
