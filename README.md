# 台股掃描整合版（重新整合，非 Deep Research 原 8 個檔案）

## 檔案
- `pattern_scanner_stage1_integrated.py` — 由使用者 `pattern_scanner_stage1_optimized(5).py` 重建；保留原策略、LINE、MIS/Yahoo 資料層
- `crt_tbs.py` — 單日與五日合成週 K，預設 **當日刺破 + 當日收復**；可設定 body 分離模式
- `momentum_strategy.py` — 動能量價突破
- `snapshot_store.py` — 盤後成功且覆蓋率達門檻才更新最近 30 個實際快照日期
- `backtest_patterns.py` — 日K事件研究，次日開盤進場，扣費用與賣出稅；不模擬盤中精確成交
- `stock_scorer_integrated.py` — 基於使用者原 `stock_scorer.py`，自由輸入評分與 GitHub 快照歷史/策略回測
- `.github/workflows/stock_scanner_integrated.yml` — cron-job.org 發 `repository_dispatch(test-scanner)` 原方法不變
- `tests/test_strategies.py` — 合成K測試

## 部署
將 `stock_scanner_integrated.yml` 放到 `.github/workflows/stock_scanner_integrated.yml`。首次上傳時，把原來的 `stock_scanner_test_fixed.yml` 停用或移除，避免同一次 repository_dispatch 跑兩個掃描、發兩次 LINE。確保 Actions 有 Contents write 權限。

`pip install -r requirements.txt`，`python -m pytest -q tests/test_strategies.py`，`python pattern_scanner_stage1_integrated.py`。

STREAMLIT: `streamlit run stock_scorer_integrated.py`。
跨 repo 讀取 GitHub 快照設定：`SCANNER_GITHUB_REPO=owner/scanner-repo`、`SCANNER_GITHUB_BRANCH=main`。私人 repo 需將 `SCANNER_GITHUB_TOKEN` 設在 Streamlit secrets 或環境變數；token 應僅擁有快照 repo 的 Contents read 權限。

## 策略與限制
- 單日／五日合成 K：實體跌幅>=5%、實體占全振幅>=60%、靠近低點收盤，五日合併另要求至少3次逐日收盤下跌。這些是**可修改研究門檻**。
- 預設 `CRT_TBS_MODE=wick`：形成 K 後 1-3 日內當日跌破 CRT low 並收回，且同一區間此前未被 sweep，成交量只影響分數。
- `CRT_TBS_MODE=body`：前一已完成日K收破 CRT low、次日收復；此為研究報告變體，**不是使用者指定預設**。
- 不以300,000元或手續費折數限制掃描訊號；所有策略返回停損參考價，交易須自行衡量。
- Streamlit 預設本金30萬元、2.8折；原本的「技術分數回測」最低手續費仍未納入，新的策略事件回測有獨立 min fee。
- 正式快照僅在台灣時間14:10後、有效今日MIS資料與實掃比例均>=80%時寫入。每日最後一次合格執行替換當日檔案；同日覆蓋率更低不覆蓋。
- 沒有整合市場交易日曆判斷是否「缺漏」交易日；30個檔案是最近30個有成功掃描的日期，若某交易日失敗將沒有快照。
- 目前不包含回測的實際滑價、漲跌停無法成交、除權息調整及成交順序。請先在模擬環境驗證。


## 副線研究：互動式 K 線決策訓練（V1.2｜四模式）

- **訓練程式：** training_app/；詳細中文說明請見 training_app/README.md。
- **第一階段｜成功組：** 只看成功案例，按「揭露複盤圖」後再「下一題」。
- **第二階段｜失敗組：** 只看失敗案例，操作同上。
- **第三階段｜進階組：** 混合所有*訓練案例*，保留買入／不買及獨立練習統計，但絕不使用保留的實戰驗收案例。
- **實戰驗收｜匿名混合：** 同樣使用買入／不買與決策統計，但用獨立保留題庫，與進階練習成績完全分開。選擇後才解鎖複盤圖。
- **版面：** 預設桌機、iPad、iPhone 緊湊自適應，圖片依視窗高度縮放，可切換放大。
- **16 案例試用：** 現有 8 成功＋8 失敗、共 32 張圖片；其中 12 個案例進入訓練（成功 6、失敗 6），另保留 4 題測試驗收介面。這 4 題不足以證明真實交易效益。
- **Drive 自動載入：** 可在私有 Streamlit 設定唯讀服務帳號與來源資料夾後，自動載入固定 16 案例 ZIP，免每次手動匯入。ChatGPT 的 Drive 連線不會自動給 Streamlit 權限。正式「所有案例」動態索引及每日 200 題尚待擴充。
- **績效資料：** 第一版只具 8 模式淨 R 摘要；淨報酬率 % 與固定本金損益元欄位已預留，待主線相同出場與成本計算結果同步，**不可直接從 R 推算百分比**。
- **資料保存：** 練習進度及驗收決策保存在本機 SQLite；私人 ZIP、解答、金鑰不加入 Git。無 LINE 推播、無券商交易、不改正式掃描器及任何原本 GitHub Actions。
- **啟動：**

    python -m pip install -r training_app/requirements.txt

    python -m streamlit run training_app/app.py

- **開發原則：** 先確認 16 案例功能／不同裝置樣式，再擴充每日 200 成功題、第二階段另加 200 失敗題、進階組多類型，並保持未揭露的獨立驗收資料集。

- **Google Drive OAuth 個人授權：** 因 GCP 安全政策可能禁止服務帳號金鑰，可使用本機 Desktop OAuth 取得離線憑證；詳見 [繁體中文 Drive OAuth 設定手冊](training_app/DRIVE_OAUTH_SETUP_ZH.md)。憑證只存私人 Streamlit Secrets，不存 GitHub；Testing 授權有 7 天期限。

## 私人圖庫容量與同步（新增）

以 Google Drive 永久保存原始圖庫、Google Apps Script（個人授權）把已核對的 PNG 逐批上傳 Supabase **Private Storage**，再由私人 Streamlit App 逐張讀取；Supabase PostgreSQL 繼續保存練習紀錄。首批 16 案例 32 張 PNG 約 5.94 MB，不公開研究圖庫、不依賴 Streamlit 七天測試 OAuth。

目前只完成首批 16 題的同步模組，還沒有啟用新的 Apps Script 或將私人 Storage 金鑰設定到使用者環境；請依 [繁體中文 Private Gallery 部署教學](training_app/PRIVATE_GALLERY_STORAGE_ZH.md) 配置。正式數百題擴充需驗收合格的新批次，不能把未驗證事件自動當題目。此功能和原本掃描器、LINE、Kronos、研究排程相互隔離。

### K 線決策訓練副線｜第一階段成功組（2026-11-18）

目前以已核驗成功題為主，從初始 497 筆成功候選中先製作 320 題可發布的新訓練案例，加上原先 6 題成功訓練；新題仍是探索用途。失敗組、1R～2R、進階混合與新保留驗收先封存不開放。主線行情收集與回測不變。

**[第一階段成功 320 題同步操作與 QA 說明](training_app/STAGE1_SUCCESS_320_README_ZH.md)**。此版本新增獨立的 Google Apps Script 同步器（NextRound.gs），不影響正式選股程式、LINE 推播、Kronos 或 Supabase 已有訓練紀錄。
