# Streamlit 顯示「無法讀取歷史訓練輪次」修復與驗收

## 現象

2026-11-20，在 iPad 開啟 `jay-training-app.streamlit.app`，原本 6/6 完成的第一階段成功組在新版部署後，出現紅色提示：

> 無法讀取歷史訓練輪次，請確認 PostgreSQL 連線。

此錯誤是在新增「開始新一輪」功能之後才出現。舊版 PostgreSQL 的 `decisions` / `practice_views` 之前已可保存跨裝置進度；**此警告本身不等於舊紀錄遺失**。

新版程式原本會在**每次**連線時執行新增表格和索引的 `CREATE TABLE / CREATE INDEX`，若資料庫角色不允許 DDL、表格尚未完成遷移或其他 SQL 異常，會通通被遮成通用的連線訊息。截圖無法判斷當下的確切 SQLSTATE；不能宣稱只是一個連線密碼錯誤。

## 本次修正

- Streamlit 對 PostgreSQL 僅執行日常資料讀寫，不再每次啟動或重新整理都自動建立資料表。**本機 SQLite** 測試環境仍可自動初始化資料表。
- 缺新表、缺權限、連線異常分別顯示安全的 SQLSTATE 分類，不印出敏感 DSN、主機、密碼或原始錯誤訊息。
- 錯誤發生前會先查詢舊版 `practice_views` 的學習題數，若成功就顯示舊紀錄仍在。
- 新增一次性、非破壞性的 PostgreSQL 建表 SQL；使用管理員登入 Supabase SQL Editor 執行，包含 RLS 與撤銷 `anon`／`authenticated` 的公開 API 讀寫權限。
- **不修改、不清空** `public.practice_views`、`public.decisions`、圖片 Storage、主線研究或任何 OAuth Secrets。

## 一次性建立輪次資料表（必要）

1. 開啟 Supabase Dashboard → 專案 `kline-training` → **SQL Editor**。
2. 取得本 repo 的完整 SQL [round_schema_migration.sql](sql/round_schema_migration.sql)，從 `BEGIN;` 到最後的唯讀查詢全部複製，貼進 SQL Editor。
3. 先檢查是自己的 `kline-training` 專案，按 **Run**。
4. 執行結果應沒有 SQL Error；第一個 SELECT 有 `old_stage1_views`、`new_stage1_rounds`、`new_stage1_round_items` 三欄。假如舊版先前共完成 6 題，`old_stage1_views` 預期為 6；兩個新表的資料數在第一輪開始前通常為 0。
5. 第二個 SELECT 會列出兩個新表，`rls_enabled` 都應為 `true`。
6. 回 Streamlit，重新整理網頁，應看到「目前已發布成功題：6 題」與「開始新一輪｜隨機 6 題」。
7. 按開始新一輪，揭露後按下一題，預期顯示「第 1 輪學習 1/6」。刷新 iPad、改用 iPhone 相同 `local` 學員代號，確認一樣是 1/6。
8. 若網頁仍顯示錯誤，只截圖**安全 SQLSTATE** 和操作畫面，不要貼 PostgreSQL 連線字串、API Key、OAuth Token 或完整伺服器日誌。

如果 `CREATE TABLE IF NOT EXISTS` 表示表已存在，這是正常情況。若遇到欄位不一致（42P??）或 RLS/權限錯誤，請停止，不要 DROP TABLE 或修改已有資料，先核對 SQL Editor 顯示的錯誤代碼。

## 為什麼不用重設所有表格？

舊版 `practice_views` 是「每位學員／圖庫來源／模式／題目」唯一完成記錄；新的輪次採獨立的 `training_rounds` 與 `training_round_items`，一題可以在不同輪重新出現，但舊紀錄原樣保存。**沒有執行 DELETE、TRUNCATE、DROP 或清除既有答案資料**。

目前 Supabase 仍只有 6 道**已發佈**的成功 TRAIN 題，因此即使輪次系統恢復，也只會抽到 6 道。新 320 題必須先通過 Google Apps Script 檢查並同步 Supabase Private Storage，才會出現「隨機 200 題」。

## 安全提醒

- 這份 SQL 僅執行於**自己的** Supabase SQL Editor，不能直接貼到 Streamlit Secrets。
- 不修改 `TRAINER_DATABASE_URL`。它之前已正常保存跨裝置資料；錯誤來自新版輪次功能，先檢查資料表遷移，不能直接認為資料庫密碼失效。
- 不開啟 Supabase 公開 Storage，不新增匿名讀取政策。
- 若你使用自訂受限 PostgreSQL 連線角色（不是 Supabase 管理員），新表需要由管理員適當授權；**不可直接把高權限金鑰放在使用者前端**。
