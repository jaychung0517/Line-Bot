# 2026-11-16｜主線 V1.3 加權「價格」指數 → EMA5/10/20 → E0～E4 市場濾網

## 最新真實來源進度與不能提前放行的條件

- 來源：FinMind Free `TaiwanVariousIndicators5Seconds`，**2021/09～2026/11/13 1,262 個候選交易日均已取得原始 13:30 指數值**。使用者私人 GitHub/Drive 的 4 批 5 秒原始 JSON SHA 已逐檔重播，原始提供商 SHA/交易日/模擬事件 T 日期核對正常。這是**價格指數，不是 Total Return 報酬指數**。
- 和原封存三份 V1.3 研究事件 ZIP 的 **171,034 個（股票代碼、T 日）唯一訊號**精確內連，全部有同日指數，無漏接 1 日。
- 官方 TWSE 2022–26 年年初／年尾的 10 個已知價位錨點全一致；另 2026/11/02～11/13 官方每日市場成交資訊 10 個交易日，對照最新來源候選收盤**全部一致**（其中 11/12、11/13 與原先 10 錨點重疊）。官方網址 <https://www.twse.com.tw/zh/trading/historical/fmtqik.html>；已刊印歷年 Fact Book 的 Daily TAIEX（2022～25 官方表）位於 <https://www.twse.com.tw/zh/about/company/factbooks.html>。
- **剩餘正式驗收缺口**：獨立官方原始「全部交易日曆」與「每一天的正式收盤價格」尚沒有具權利與 SHA 的完整原始檔，2022～2026 全期不可稱 SOURCE_ACCEPTED。TWSE 網站使用條款第6條限制**未經同意之自動化擷取下載**，不能用爬蟲規避。政府資料集 11755 只提供**最新月份**；不能假裝由最新月直接取得五年歷史。

## 已執行的探索試算，明示仍非正式回測

在同一 171,034 筆 code+T 母體，全部 11 個既有 E0～E4／舊 E3 模擬版本共 **1,881,374 行**，確認原事件 T 收盤時點的加權價格指數 `C_T > EMA5_T / EMA10_T / EMA20_T`，**只在 T 收盤後決策、最早 T+1 進場**。原始來源 SHA 與模擬 mode/status/R 完整保留，不修改任何出場規則；不把 INVALID_STRUCTURE/NO_ENTRY/INELIGIBLE_TARGET/RIGHT_CENSORED 當0R。

- E0_EMA5 已完成交易淨R：不限 **−0.1347R**；大盤 >EMA5 **−0.1075R**；>EMA10 **−0.1080R**；>EMA20 **−0.1177R**。
- E0_EMA10：不限 **−0.1392R**；>EMA5 **−0.1061R**；>EMA10 **−0.1081R**；>EMA20 **−0.1201R**。
- 九個主要出場政策全期各條件**無一個平均已完成交易淨 R >0**。分年某些 E1／E2 >0 但 2024～26 未穩定；例如 E0_EMA5 2026 年不限−0.1509R、>EMA5−0.1559R。不可將全期較少虧誤稱正期望。
- 日期群集／按年份分層的 2,000 次抽樣（僅 E0_EMA5）：「大盤>EMA5」已完成交易組相對「未通過」組均值差 **+0.0964R**、95%區間約 [+0.054,+0.139]；這是不同交易集合、不是同筆交易改善，也沒有調整同股票雙向群集、多重比較及 portfolio PnL。
- 已完成區間 conditional R**不是**全訊號期望值、投資組合淨報酬或實盤獲利；PIT普通股／權益、成本一致性、部分出場、同時間持倉現金／可成交性仍要驗證。

### 研究檔案已存使用者原有 Drive 位置（私人）

- [四頁繁體中文探索報告](https://drive.google.com/file/d/1bRKL9VCalJk0zESleKDDa74I4U0xo0gM/view)
- [私人衍生資料及 SHA、候選日 EMA、逐年／模式研究、官方 2026/11 10 筆對照 ZIP](https://drive.google.com/file/d/1s-ljpa1fVbs2YwStyVcexMeBczy_wI5R/view)

## 正式閘門與同一次執行

新增研究隔離模組 `research_backtest/v13_taiex_price_market_gate.py`：需有另一份合法取得的 TWSE 全日官方價位 CSV `date,official_spot_close,source_id` 與逐 byte SHA、人工驗證來源及授權、全年官方獨立日曆證據；若 1,262 日有任一日期不一致、單日價差 >0.02、來源 SHA 不一致或授權不明，則**整個正式績效工作拒絕運行**。

當 `accepted_market_daily` 全部通過，**相同 CLI 執行中**立即計算原始 code+T 母體四個 M0（不限）、M1（EMA5）、M2（EMA10）、M3（EMA20）的 E0～E4 九個主出場變體與舊 E3 兩個對照，依年輸出私有 CSV＋明確標記 completed-only、portfolio/PIT 尚待驗證。這個程式只做研究，**沒有**網路請求、GitHub secrets 讀取、TWSE 爬取、LINE 推播、Kronos、券商下單或修改主線正式選股程式。

正式 gate 尚未通過前，上述「探索試算」留作預告對照；不可升級成正式排名／實盤訊號。使用者明確指示：資料驗收一過，**不必再等人工確認，立即進入正式大盤濾網績效研究**。
