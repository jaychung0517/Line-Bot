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


## 副線研究：互動式 K 線決策訓練（V1.1｜16 案例）

- 程式目錄：training_app/；完整繁體中文操作說明請見 training_app/README.md。
- **訓練與驗收完全分開**。第一階段成功組；第二階段成功／失敗分組練習；第三階段預留普通、邊界、洗盤及偽成功組；實戰驗收使用保留、未參與分類訓練的匿名混合題。
- 2026-11-16 MVP 使用 Google Drive 私人圖庫 **8 個成功與 8 個失敗、共 32 張盲看與揭露圖**。其中 12 個案例為訓練題，4 個為驗收流程試題；4 題不能推論實際績效。
- 點「買入」或「不買」**並儲存決策後才揭露**；以買入成功比例作核心觀察指標，輔以買入筆數／比例與八出場模式淨 R 摘要。案例來源標記 EXPLORATORY_ONLY，非正式交易績效。
- 程式碼不含私有 K 線圖庫或結果 CSV，也不額外請求 FinMind／證交所資料。請從 Google Drive 私人研究資料夾取得指定 ZIP，在網頁上傳或放在本機 training_app/data/cases16.zip。
- 啟動指令（在 repo 根目錄執行）：

    python -m pip install -r training_app/requirements.txt

    python -m streamlit run training_app/app.py

- 第一版先確認操作、圖像顯示、SQLite 決策保存與統計，再擴充每日 200 個成功案例、第二階段另加 200 個失敗案例與第三階段多類別。**不影響**現有掃描器、LINE、Kronos、大型回測資料品質工作及 Actions 排程。
