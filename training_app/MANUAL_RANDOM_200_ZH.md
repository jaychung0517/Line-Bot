# 第一階段「手動開始一輪」｜最多 200 題、隨機與跨裝置進度

## 為何 iPad 仍顯示 6/6？

截至 2026-11-20，使用者 iPad 看到：
- 來源：Supabase 私有圖庫（PNG 按需載入）
- 第一階段：成功組 6/6，舊版 6 題已全部揭露

這正確反映**目前網站可讀到的成功 TRAIN 案例只有 6 題**，並非 iPad 故障。已生成的 320 個新成功案例存放在私人 Google Drive ZIP，但必須由使用者的 Apps Script QA 並同步到 Private Bucket、發布 catalog.json，網站才會讀到。按鈕不能憑空產生未同步的 200 題。

參照 [第一階段 320 題同步手冊](STAGE1_SUCCESS_320_README_ZH.md)。

## 新介面

第一階段上方新增：

- 「目前已發布成功題：N 題」：由私人 Supabase catalog 的成功 TRAIN 記錄計算。
- 「開始新一輪｜隨機 X 題」：X = min(200, N)。只有 6 題時只選 6 題，絕不假裝 200 題。
- 「更新題庫」：清除 Streamlit catalog 快取，重新向 Supabase Private Storage 讀取已發布批次，不必等 30 分鐘。
- 「第 K 輪學習 a/X」：每一輪與揭露完成記錄保存在新的 PostgreSQL 表，跨裝置同步。

每輪優先選擇之前輪次還沒看過的案例，再隨機排序；當全部題目曾經出現過，就重新循環。先看盲看圖，按「揭露複盤圖」，最後按「下一題」才標記完成。重新開新輪不會刪除舊輪、之前 V1.2 的 practice_views 或 decisions。

如果新圖庫正在同步，已完成的批次在 catalog 發布後按「更新題庫」就可出現。可以繼續目前輪次或按「開始新一輪」抽最新題庫；未完成的批次不會提前顯示。

## 上線及驗收

1. 新功能 PR 的 Python/JavaScript 檢查全部通過後才合併 main；Streamlit Cloud 自動載入更新，不必手動修改 Secrets。
2. 重新開啟第一階段，看到「開始新一輪」與「更新題庫」。若新圖庫未上傳應顯示「目前已發布成功題：6 題」。
3. 點「開始新一輪｜隨機 6 題」可重練原有 6 題，且原本完成紀錄不會刪除。
4. 在私人 Apps Script Kline Private Gallery Sync 專案新增 NextRound.gs 並設定 NEW_ROUND_FOLDER_ID，重複執行 validateNextRoundOnly 七次（每次驗證一包），再執行 installNextRoundTrigger 分批同步 320 題；原本 Code.gs 不需更改。詳見 [同步手冊](STAGE1_SUCCESS_320_README_ZH.md)。
5. 全部七包圖庫正式發布後，按「更新題庫」，預期第一階段有 326 題可用（舊6+新320）。再按「開始新一輪｜隨機 200 題」，才能建立真正的 200 題輪次。
6. 桌機與 iPad 輸入相同學員代號，檢查是否讀到相同輪次及已完成題數。每次只按需載入當前盲看或複盤圖片，不會一次傳送所有 400 張 PNG。

若開新輪次顯示 PostgreSQL 權限錯誤，檢查帳號是否允許建立 training_rounds 和 training_round_items 兩個新表；沒有刪除或覆蓋原 practice_views 與 decisions。若使用受限帳號，需由管理員在 SQL Editor 執行安全的 CREATE TABLE IF NOT EXISTS；不要因此開啟 Storage Public 或取消 RLS。

## 研究邊界

只支援第一階段成功組，1～2R、失敗組、進階模式及實戰驗收繼續保留未發布。舊題反覆練習的進度不混入日後實戰驗收成績。

所有訓練資料維持原始來源 QA；按鈕只選擇**已驗證且已發布**的案例，不修改正式掃描器、主線研究、LINE、Kronos 或既有定時工作流程。
