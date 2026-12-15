# 模擬下單：停損單 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 買入時或持有中可掛停損價；每天依日 K 檢查，碰到就以 min(開盤, 停損) 自動出場，試算表多 L「停損價」、M「停損生效日」。

**Architecture:** `Trade` 多兩個欄位，`sheet.py` 讀寫 L/M 並把表頭延伸成 13 欄；純函式 `rules.stop_hit` 判斷觸發；`ledger` 在補價流程（頁面重讀＋15:40 fill job）裡套用，另有設定／清除停損的動作；元件加輸入框、對話框、停損虛線與「停損」標記。

**Tech Stack:** Python 3.11/3.13 標準庫、Streamlit 頁面、純 HTML/JS 元件（lightweight-charts）、unittest/pytest、Playwright（scratch 檢查）。

**Spec:** `docs/superpowers/specs/2026-12-15-sim-stoploss-design.md`

## Global Constraints

- 表頭 L「停損價」、M「停損生效日」；A–K 不變；HEADER 共 13 欄。
- 觸發：生效日（含）起、買進成交日（含）起、待收盤時到賣出日（含）止，第一根「最低 ≤ 停損」的 K 棒；賣出日＝那天，賣出價＝min(開盤, 停損)，備註接「停損 {停損:g} 觸發」（`append_note`）。
- 生效日：買入時設＝`next_trading_day(點擊日)`（＝開盤成交日）；之後設定／修改＝`next_trading_day(今天)`；手動填 L、M 空白 → 程式補 `next_trading_day(今天)`。
- 停損價須 > 0 且 < 最新收盤價（有 K 棒時），否則 LedgerError「停損價 X 要低於最新收盤價 Y；要出場請按賣出」。
- 獲利出場維持甲案（按下賣出那天的收盤價）；同一天停損與待收盤賣出都成立 → 停損優先。
- L/M 有內容但認不出來 → locked（只顯示不寫）。
- 價格寫數字（`_num`）、日期寫 `YYYY/MM/DD`（`_slash`）。
- 不動影子掃描與週報、正式掃描器、LINE、snapshots、Supabase、型態訓練。

## Review Focus

- 往上移停損（設定日之前就有低於新停損的 K 棒）→ 不能被生效日前的低點誤觸發（Task 2 測試）。
- 試算表手動填停損價、生效日空白 → 補成下一個交易日，不回溯觸發（Task 2 測試）。
- 停損 ≥ 最新收盤價、輸入「abc」「0」「1,050」 → 前兩者拒絕、最後一個當 1050（Task 2 測試）。
- 正式表目前 11 欄且有資料 → 只寫 L1:M1；L1 有自己的內容 → 不覆寫、報表頭不符（Task 1 測試）。
- 觸發後重複補價（頁面一直重讀、15:40 再跑）→ 只寫一次、備註不重複（Task 2 測試）。

---

### Task 1: 停損欄位與觸發規則（rules、sheet）

**Files:**
- Modify: `training_app/sim/rules.py`、`training_app/sim/sheet.py`
- Test: `training_app/tests/test_sim_rules.py`、`training_app/tests/test_sim_sheet.py`

**Interfaces:**
- Produces: `Trade.stop: float | None = None`、`Trade.stop_from: str | None = None`（ISO 日期，放在 `chain` 後面）；`rules.stop_hit(t: Trade, bars: dict) -> tuple[str, float] | None`；`rules.stop_exit(t: Trade) -> bool`（有停損、賣出日 ≥ 生效日、賣出價 ≤ 停損）；`sheet.HEADER`（13 欄）；`ensure_header` 可從 9 或 11 欄延伸。

- [ ] **Step 1: 寫失敗測試**
  - `test_sim_rules.py` `StopHitTests`（點擊 12/14、成交 12/15、停損 100、生效 12/15）：
    - 12/16 開 102 低 98 收 99 → `("2026-12-16", 100.0)`
    - 12/16 開 99 → `("2026-12-16", 99.0)`
    - 12/16 開 102 低 100.5 → `None`
    - 生效 12/16、12/15 低 99、12/16 低 100.5 → `None`
    - 12/15（成交日）開 97 低 96 → `("2026-12-15", 97.0)`
    - 待收盤賣出日 12/16、12/16 低 98 → `("2026-12-16", 100.0)`；12/16 未碰、12/17 低 90 → `None`
    - 已出場、locked、沒停損、沒生效日 → `None`
    - `stop_exit`：停損 100 生效 12/16、12/16 賣 100 → True；12/15 收盤賣 99（生效前）→ False；賣 105 → False
  - `test_sim_sheet.py`：`len(HEADER) == 13`、`HEADER[11:] == ["停損價", "停損生效日"]`；Trade(stop=100.5, stop_from="2026-12-16") → 列尾 `["100.5", "2026/12/16"]`、讀回相同；L「abc」或 M「下週」→ locked；L「100」M 空白 → stop 100、stop_from None、不 locked；11 欄表頭＋資料 → `ensure_header` 只寫 L1:M1、資料列不變；9 欄表頭 → 寫 J1:M1；`BASE_HEADER+["產業","產業鏈","心得"]` → ValueError 且不改；讀取範圍改為 `'我的觀察清單'!A1:M`。
- [ ] **Step 2: 跑測試確認失敗**：`cd training_app && python -m pytest -q tests/test_sim_rules.py tests/test_sim_sheet.py` → 新測試 FAIL。
- [ ] **Step 3: 實作**：`stop_hit` 用 `fill_buy(t.click, bars)` 取成交日，起點 `max(stop_from, 成交日)`、終點 `t.sell_date or bars["d"][-1]`；`ensure_header` 找第一個與 HEADER 不同的欄 k（k ≥ 9 且 head[k:13] 全空白）→ `update_range(1, k, HEADER[k:])`。
- [ ] **Step 4: 跑測試確認通過**（同上指令，全過；既有 `len(HEADER)==11`、`A1:K` 斷言改成新值）。
- [ ] **Step 5: Commit**「模擬下單：停損欄位與觸發規則」。

### Task 2: 停損動作與補價（ledger）

**Files:**
- Modify: `training_app/sim/ledger.py`
- Test: `training_app/tests/test_sim_ledger.py`

**Interfaces:**
- Consumes: Task 1 全部。
- Produces: `STOP_COL = 11`；`parse_stop(s: str) -> float | None`（空白 → None；去逗號；非數字或 ≤ 0 → LedgerError）；`buy(..., industry="", chain="", stop: float | None = None, holidays: set[str] | None = None)`；`set_stop(store, key, stop: float | None, now, holidays, bars: dict | None) -> Trade`（只寫 L:M；已按賣出 → LedgerError「已按賣出，不能再改停損」）；`needs_stop_check(t) -> bool`（未出場、未 locked、有停損與生效日）；`fill_stop_from(store, today: str, holidays) -> int`；`trade_views` 多 `stop`、`stop_from`、`stop_exit`；`_parse` 錯誤訊息「第 N 欄以後可以自由加」。

- [ ] **Step 1: 寫失敗測試**（`StopTests`，用 `tpe()`、`store_with()`、可加 12/15–12/17 的 BARS）：
  - `parse_stop`：「100」→100.0、「1,050」→1050.0、「」→None、「abc」「0」→LedgerError。
  - buy 帶停損 100（12/14 晚上）→ L/M＝`100`／`2026/12/15`；停損 ≥ 最新收盤 → LedgerError 且沒新增列。
  - set_stop：12/16 設 110 → stop_from 12/17、只改 L:M（其他格不變）；stop=None → L/M 清空；已有賣出日 → LedgerError。
  - 往上移：持有中 12/16 晚上設 110，K 棒 12/16 低 105 → refresh 不觸發；12/17 低 109 → 觸發 `("2026-12-17", min(開, 110))`。
  - refresh_prices 觸發：賣出日、賣出價、報酬率、備註「…；停損 100 觸發」寫入 E:M；再跑一次回傳 0、備註不重複。
  - 待收盤賣出（甲案）同日碰停損 → 賣出價＝停損價。
  - fill_stop_from：手動 L=100、M 空白 → M＝下一個交易日；回傳 1；再跑回傳 0；之後 refresh 不回溯觸發。
  - trade_views 帶 `stop`、`stop_from`、`stop_exit`。
  - 既有 `test_sim_ledger.py:87` 斷言改成含 L/M 的長度。
- [ ] **Step 2: 跑測試確認失敗**：`cd training_app && python -m pytest -q tests/test_sim_ledger.py`。
- [ ] **Step 3: 實作**：`_fill` 補完買入價後先 `stop_hit`，命中就設賣出日／價、接備註並 return；`refresh_prices` 取 K 線與寫入的條件改成 `needs_price or needs_stop_check`，備註有變寫 `SELL_COL:`，否則 `BUY_COL:`。
- [ ] **Step 4: 跑測試確認通過**：`cd training_app && python -m pytest -q`（全部）。
- [ ] **Step 5: Commit**「模擬下單：停損設定、觸發出場與補生效日」。

### Task 3: 頁面與 fill job 接線

**Files:**
- Modify: `training_app/sim_page.py`、`training_app/sim/fill_job.py`
- Test: `training_app/tests/test_sim_fill_job.py`

**Interfaces:**
- Consumes: Task 2。元件事件：`{type:"buy", code, note, stop}`、`{type:"stop", id, stop}`（stop 為字串，空白＝清除）。

- [ ] **Step 1: 寫失敗測試**（fill_job）：9 欄表頭 → 延伸成 13 欄 HEADER；持有中有停損且 K 棒碰到 → 出場、輸出含「補 1 筆價格」；手動 L、空白 M → 補上 M；既有 `rows[1][9:]` 斷言改 `[9:11]`。
- [ ] **Step 2: 跑測試確認失敗**：`cd training_app && python -m pytest -q tests/test_sim_fill_job.py`。
- [ ] **Step 3: 實作**
  - fill_job：`refresh_prices` 後呼叫 `fill_stop_from(store, today, holidays)`，輸出「補 N 筆價格、M 筆產業」不變（停損出場算在價格筆數）。
  - sim_page：buy 用 `ledger.parse_stop(ev.get("stop",""))`、傳 `stop=`、`holidays=`；新 kind `"stop"` → `ledger.set_stop(..., get_bars(code, today))`，訊息「已設定 {code} 停損 {x:g}，{md(stop_from)}起生效」／「已清除 {code} 的停損」；`wrote` 列表加 `"stop"`；重讀時的補價條件加 `needs_stop_check(t) and stop_hit(t, get_bars(t.code, today))`；有停損沒生效日的列 → `fill_stop_from`。
- [ ] **Step 4: 跑測試確認通過**：`cd training_app && python -m pytest -q`、`python -m compileall -q sim_page.py sim`。
- [ ] **Step 5: Commit**「模擬下單：頁面與補資料接上停損」。

### Task 4: 元件畫面

**Files:**
- Modify: `training_app/sim/component/index.html`
- Test: scratch Playwright 腳本（不進 repo）

- [ ] **Step 1: 實作**
  - 今日訊號：備註旁加 `<input id="stop" inputmode="decimal" placeholder="停損價（選填）" aria-label="停損價">`，買入事件帶 `stop`；提示文字加「有填停損 → 成交當天起生效」。
  - 庫存：列表副標與圖頭加「停損 X」，`stop_from > A.sell_date` 時加「（MM/DD 起）」；未待收盤、未 locked 的庫存顯示「停損」按鈕 → 對話框（數字輸入、預填目前停損、說明「{A.next_open} 起生效；留白＝清除」）→ `emit({type:'stop', id, stop})`。
  - K 線圖：庫存有停損時畫水平虛線（`createPriceLine`，title「停損」），換股或沒停損時移除。
  - 已出場：`stop_exit` 的那筆在表格與圖頭加「停損」標籤。
- [ ] **Step 2: Playwright 檢查**（seed app、iPad 直／橫、手機）：買入帶停損 → 庫存顯示停損與（起）；設定／修改／清除停損；虛線出現／消失；停損出場那筆標「停損」；console 無錯誤。
- [ ] **Step 3: Commit**「模擬下單：停損輸入、虛線與標記」。

### Task 5: 文件

**Files:**
- Modify: `training_app/SIM_TRADING_SETUP_ZH.md`（停損一節：規則、L/M 欄、手動填寫）、`README.md` 模擬下單段落一句。

- [ ] **Step 1: 更新文件**；**Step 2: Commit**「模擬下單：文件說明停損單」。

## 收尾

- 全部測試、`pytest research_v2/shadow`、`tests/test_scanner_market_closure.py` → 全過；`git checkout -- research_v2/__pycache__`；受保護路徑（`pattern_scanner_stage1_integrated.py research_v2 snapshots laoyu_signals`）對分支起點無 diff。
- 一位獨立審查者審整個分支；Critical/Important 一輪修正。
- Jay 已授權完成後合併到 main；避開 15:35–15:45 合併。合併後確認正式表 L1:M1 延伸、隔日 15:40 輸出正常。
