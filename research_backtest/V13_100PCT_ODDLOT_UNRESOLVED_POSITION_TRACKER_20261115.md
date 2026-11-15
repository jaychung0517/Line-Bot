# V1.3 2026-11-15 — 現金上限100%、零股納入、獨立未出場追蹤清冊

## 問題確認及使用者正式更正

使用者強調**從未要求投資組合最多只投入80%**，允許在風險／可交易限制內使用**100%可用資金**；不足1張1000股時走零股模擬，不得因為資金量體小而刪除符合事前條件的訊號。持股檔數僅比3/5/8/10，單筆全部原始44,883爆量訊號、A/B/C進場、EMA5/10結構性R及最佳爆量倍數、正式大盤EMA交互研究繼續為主體，組合是額外實驗。

真實查核main前版PR #132研究資金帳 `research_backtest/v13_portfolio_capacity_cash_MTM_diagnostics.py` 明確含 `MAX_EXPOSURE=0.80`；該程序確實使用了未被授權的80%限制。已在**本獨立研究分支**更正為 `MAX_EXPOSURE=1.00`，同時採用實際整數股、可少於1000股、保留零股尾數、買入費用前確認現金餘額，沒有融資，也沒有假設零股一定即時成交。不把古早80%試驗報酬當正式基準。

### 48組新真實來源重放

使用上一輪SHA已鎖定的2023–2026五批FinMind Free原始日K、44883訊號和269298個A/B/C×EMA5/10研究結果；3/5/8/10 caps×三進場×二EMA×二個只用T已知訊號的排序，共48個source-only資金帳。來源最後有效研究交易日**2026-11-13**，不得稱本日2026-11-15的即時行情。

| 同時持股上限 | 100%本金分配每檔預算(30萬元本金) | 12版模擬選入筆數中位數 | 少於1000股持股比例均值 | 期末仍未能確認平倉的持股範圍 |
|---|---:|---:|---:|---:|
|3|100000|149|45.7%|3|
|5|60000|270.5|63.7%|4–5|
|8|37500|456.5|76.6%|6–8|
|10|30000|582|81.8%|7–10|

選入次數不是同時持股，少於一張不等於零股不許交易；實際成交／委託排隊仍未驗證。**不公布哪個cap「獲利最好」**，因為歷史來源存在右設限、停復牌、除權息與增減資股數和股利實現帳本缺口。

### 新的獨立持續追蹤檔，不把欠缺報價的部位假結案

已額外輸出使用者私有 `open_positions_tracking_PRIVATE.csv`：**283筆「48個模擬組合情境中的未確認出場紀錄」**、**36個股票代碼**、**40個不重複訊號／模擬進場事件**。相同股票可能被多個cap/EMA/進場版本選中，283不等於283個真正同時或獨立實際持倉。

主要欄位：
`portfolio_variant`, `entry_policy`, `ema_period`, `portfolio_capacity`, `ranking`, `signal_date`, `code`,
`simulated_entry_date`, `simulated_entry_time_type`, `exact_clock_time_known`, `simulated_entry_price`,
`initial_structure_stop`, `structure_anchor`, `initial_risk_R0_per_share`,
`last_source_simulator_stop_at_censor`, `simulated_shares`, `odd_lot_or_partial_board_lot`,
`simulated_buy_total_incl_fee`, `source_censor_reason`, `report_source_asof_date`,
`last_available_quote_date`, `last_available_source_close`, `quote_stale_at_report_asof`,
`hypothetical_liquidation_value_after_sell_fee`, `unrealized_net_pnl_if_hypothetically_liquidated`,
`unrealized_net_R_if_hypothetically_liquidated`, `trade_exit_executed`, `live_market_price_unverified`.

**特別注意：** T+1開盤情境的確切時分秒未知，>+3%跳空回跌一檔C只知日K曾碰價，未獲真正委託成交時間/排序；因此 `exact_clock_time_known=false`，不填假時間。來源中止之後「未確認出場」**不代表一直持有到本研究結束日**。283筆中85筆是之前source K棒資料不可用而被標右設限，198筆是研究歷史來源尾端右設限，從2025～2026尾段的日期開始需要後續可合法使用的真實報價再判斷結構停損是否在何時生效。 `last_source_simulator_stop_at_censor` 是**當時最後一次計算的防守線**，不是今天有效停損價。

### 已驗收及封存

- 全部48組原始有效來源研究程式重新執行成功；研究單元測試**9項離線合成PASS**。資金現金非負、四cap嚴格遵守；原始全部44,883訊號的EMA出場結果、私人原始來源ZIP**未改寫**。
- 私有新研究檔案包含283筆未結追蹤CSV、48組100%現金帳摘要、逐日資金與估值曲線、研究程式、測試、繁中PDF。只存使用者私人研究Drive，**不把個股逐筆來源資料/部位清冊推入GitHub repo**。請用新研究 run/日期新版本寫檔，不覆蓋舊快照。
- 狀態 `PORTFOLIO_SOURCE_ACCOUNTING_DIAGNOSTIC_NO_RELATIVE_CAP_RETURN_RANKING`，不是可投資績效，也不是現在的券商帳戶持倉。

### 下一步

沿用原每小時:30研究監控/每兩小時只讀報告；如果新的原始官方行情真的提供了足夠可用的合規日期及停復牌公司行動資料，對追蹤檔另建`source_asof`的新版本，從每個原已存在的已確認支撐和當時生效防守重放，必要時從「來源未確認」轉為「可確認出場」，絕不能用資料尾端假設停損、不可偷偷更換進場條件。正式Scanner、LINE、Kronos、Secrets、券商、監控排程完全不動。所有有實際新研究結果仍須出PDF至使用者專屬資料夾並獨立讀回SHA。

