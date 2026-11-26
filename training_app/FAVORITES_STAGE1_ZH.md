# K 線訓練｜第一階段成功組「我的最愛」與盲看型態研究

## 目的與研究邊界
使用者在盲看成功組 K 線時，一眼可以辨識某些爆量前型態；把這些案例收藏後做獨立複習、主觀特徵統計及匿名匯出。這只能當作研究假設來源，不可直接宣稱找到有效選股條件。正式策略需要跟非收藏成功案例、失敗案例及樣本外年份比較。

這版只對第一階段成功組、split=TRAIN 的已發布案例啟用。2022年額外66題保留於私人 Google Drive「待發布」，等主線2016年至今來源QA完成後再批次處理；原有326題及每輪200題不變。

## 使用
1. 在第一階段的本輪訓練中，只有盲看圖顯示「☆ 加入我的最愛」；收藏後可在盲看狀態移除。揭露後不能新收藏、不能修改盲看特徵，避免結果偏誤。
2. 已收藏時可展開「我的辨識特徵」：自選低檔橫盤、低點墊高、均線收斂、沿均線緩升、量縮整理、回測支撐、突破壓力、破底翻等標籤，也可寫180字內備註。標籤是主觀觀察而非量化訊號。
3. 在成功組切換「學習檢視 → 我的最愛」，可獨立看盲看／複盤圖、查詢標籤統計、匯出匿名 CSV。此功能不增加本輪學習完成進度。
4. 收藏記錄使用 reviewer + dataset_sha + chart_id 去重，獨立存放於 Supabase PostgreSQL 的 training_favorites，跨裝置共用 reviewer 即可讀取；重新開輪次不會消失。
5. CSV僅有匿名 dataset_sha/chart_id、標籤、備註、收藏時間；沒有股票代碼、日期、事後R、績效或私有API金鑰。後續主線若要研究共通性，需用受控資料來源與原始時點特徵對照。

## Supabase SQL Editor 一次性遷移
在 Supabase Dashboard → SQL Editor → New query 執行：training_app/sql/favorites_schema_migration.sql。
這份 SQL 只新增 public.training_favorites，啟用 RLS，撤銷 PUBLIC/anon/authenticated 表格權限。不清除、不更動原本的 practice_views、training_rounds、training_round_items、decisions。
GitHub 程式更新不會自動執行 Supabase SQL。未執行遷移時會顯示「我的最愛尚未啟用」，但原本的訓練功能照常運作。執行成功後刷新 Streamlit 即可。
跟既有輪次表一樣，只有 Streamlit 私人後端 PostgreSQL 角色能操作；若你的登入角色不是表格擁有者，須對該角色個別授予最小權限，不能開放 anonymous Web API。

## 驗收
- 成功 TRAIN 盲看可一鍵收藏、移除、選擇標籤、保存備註，重新整理、跨裝置、重新開輪次皆保留。
- 失敗、普通、VALIDATION／保留驗收類別無法透過 API 或畫面新增收藏，也不會被收藏畫廊洩漏。
- 收藏複習與下載 CSV 不改變訓練完成進度，揭露之前不提供事後結果。
- 沿用 st.fragment、PostgreSQL 連線池、SHA256 PNG 驗證與預載；iPad/桌機實測切圖速度應盡可能維持 1～2 秒。
- 收藏標籤次數屬描述性資料，不能拿來宣稱具有淨報酬優勢；正式選股規則須另做 T−1 可用資料、樣本外與成本後回測。
- 不修改主線、正式掃描器、LINE、Kronos、Google Apps Script、Private Storage 或現有題庫。
