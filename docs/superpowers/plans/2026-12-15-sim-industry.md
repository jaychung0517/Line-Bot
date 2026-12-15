# 模擬下單：產業類別欄位 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 觀察清單每筆自動記下官方產業別（J 欄）與櫃買產業鏈細分類（K 欄），已出場頁可依產業看勝率與報酬率。

**Architecture:** 官方產業別由頁面已在抓的 FinMind TaiwanStockInfo 一起解析；櫃買產業鏈由新模組爬取成 repo 內的 JSON（每週工作流程更新）。試算表 HEADER 由 9 欄延伸成 11 欄；買入時寫入、頁面重讀與 15:40 fill job 補上空白者。

**Tech Stack:** Python 3.11/3.13 標準庫（urllib、json、re）、Streamlit 頁面、純 HTML/JS 元件、GitHub Actions。

**Spec:** `docs/superpowers/specs/2026-12-15-sim-industry-design.md`

## Global Constraints

- J 欄表頭「產業」、K 欄表頭「產業鏈」；A–I 欄不變。
- 官方產業別正規化規則與 `research_v2/mainline/events.load_industry` 相同（_EXCLUDE、_RENAME、母類「電子工業」有細類時去掉、優先上市櫃、最新日期、非「其他」）；全是排除類別時：任一類別含「ETF」→「ETF」，否則取第一個原始類別。
- 產業鏈欄格式：依平台產業鏈順序，`產業鏈：細項1／細項2；產業鏈：細項…`（細項內本身可能含「、」）。
- 不新增付費資料源；不改影子掃描與週報、正式掃描器、LINE、snapshots、Supabase、型態訓練。
- fill job 可以把 9 欄表頭延伸成 11 欄（只寫 J1:K1）；4 欄舊表仍只由頁面遷移。
- 所有新文字欄寫入時加 `'`（沿用 `_text()`），讀回 `_unquote`。

## Review Focus

- J1／K1 已被使用者放了別的內容（9 欄表頭後面不是空白也不是「產業／產業鏈」）→ 不覆寫，報「表頭不符」錯誤（Task 2 測試）。
- 查不到產業的代碼（ETF、新上市、FinMind 失敗回空）→ 欄位留白，不報錯，下次再補；不會每次都寫入（Task 3 測試）。
- 被手動改壞（locked）的列 → 補產業也不能寫（Task 3 測試）。
- 櫃買網站改版或被擋，抓到的產業鏈數量異常 → 不覆寫舊對照表、工作流程失敗（Task 1 測試）。
- 名稱或產業含「=」「+」開頭 → 以文字寫入不被當公式（沿用 `_text()`，Task 2 測試）。

---

### Task 1: 櫃買產業鏈對照表（爬取、格式、每週更新）

**Files:**
- Create: `training_app/sim/chains.py`
- Create: `training_app/sim/ic_chain.json`（由 CLI 實際產生後提交）
- Create: `.github/workflows/ic_chain_refresh.yml`
- Test: `training_app/tests/test_sim_chains.py`

**Interfaces:**
- Produces: `parse_chain_page(html: str) -> tuple[str, list[tuple[str, list[str]]]]`（產業鏈名稱、[(細項, [代碼…])…]，去重、保持頁面順序）；`chain_codes(index_html: str) -> list[str]`；`crawl(fetch, sleep=1.0) -> dict[str, list[list[str]]]`（代碼 → [[產業鏈, 細項], …]）；`format_chain(pairs: list[list[str]]) -> str`；`load_chains(path=DEFAULT_PATH) -> dict[str, str]`（代碼 → 格式化字串；檔案不存在或壞掉回 {}）；常數 `MIN_CHAINS = 40`、`MIN_CODES = 1500`、`DEFAULT_PATH = Path(__file__).with_name("ic_chain.json")`。CLI：`python -m sim.chains --out PATH`，數量低於門檻時 exit 1 且不寫檔。

- [ ] **Step 1: 寫失敗測試** `test_parse_chain_page_dedupes_and_keeps_order`（兩個 `companyList_FM00 title="伺服器"` 區塊重複出現、含 `stk_code=6669`、`stk_code=2376` → 只出現一次、順序不變；產業鏈名稱取自「…產業鏈簡介」）、`test_format_chain_groups_by_chain`（`[["人工智慧","運算設備"],["電腦及週邊設備","伺服器"],["電腦及週邊設備","散熱片、風扇馬達、散熱模組"]]` → `"人工智慧：運算設備；電腦及週邊設備：伺服器／散熱片、風扇馬達、散熱模組"`）、`test_crawl_refuses_thin_result`（假 fetch 只回 2 條鏈 → CLI main 回傳 1、輸出檔不存在）、`test_load_chains_missing_or_bad_file_is_empty`。
- [ ] **Step 2: 執行確認失敗** `cd training_app && python -m unittest tests.test_sim_chains -v` → ImportError。
- [ ] **Step 3: 實作 `sim/chains.py`**（urllib + User-Agent、每頁間隔 sleep、JSON 結構 `{"updated": "YYYY-MM-DD", "source": "https://ic.tpex.org.tw/", "codes": {...}}`）。
- [ ] **Step 4: 執行確認通過**，再實際跑 `cd training_app && python -m sim.chains --out sim/ic_chain.json`，Expected：印出 chains ≥ 40、codes ≥ 1500；`load_chains()["6669"]` 含「伺服器」。
- [ ] **Step 5: 工作流程** `ic_chain_refresh.yml`：`workflow_dispatch` + `schedule: cron "17 18 * * 6"`；`permissions: contents: write`；checkout、setup-python 3.11、`cd training_app && python -m sim.chains --out sim/ic_chain.json`；`git diff --quiet` 否則以 github-actions bot 提交「模擬下單：更新櫃買產業鏈對照表」並 push（`git pull --rebase` 後重試 3 次）。
- [ ] **Step 6: Commit**（chains.py、ic_chain.json、workflow、測試）。

### Task 2: 試算表 11 欄、官方產業別解析

**Files:**
- Modify: `training_app/sim/rules.py`（Trade 最後加 `industry: str = ""`、`chain: str = ""`，放最後以免動到位置參數呼叫）
- Modify: `training_app/sim/sheet.py`、`training_app/sim/prices.py`、`training_app/sim/ledger.py`（`_parse` 錯誤訊息改「第 L 欄以後可以自由加」）
- Test: `training_app/tests/test_sim_sheet.py`、`test_sim_prices.py`

**Interfaces:**
- Produces: `HEADER`（11 欄）、`BASE_HEADER = HEADER[:9]`；`trade_to_row` 回傳 11 格（J=`_text(industry)`、K=`_text(chain)`）；`row_to_trade` 讀 J/K（`_unquote`）；`ensure_header(store)`：`HEADER` 直接返回、空白寫 HEADER、OLD_HEADER 照舊遷移、`BASE_HEADER` 且 J1:K1 空白 → `write_header(HEADER)`、其他 raise ValueError。`prices.industry_map(rows: list[dict]) -> dict[str, str]`、`prices.fetch_stock_info(token="") -> tuple[dict[str, str], dict[str, str]]`（names, industries；失敗回 ({}, {})）；`fetch_names(token)` 改為 `fetch_stock_info(token)[0]`。

- [ ] **Step 1: 寫失敗測試**：`test_row_has_industry_columns`（Trade(..., industry="半導體業", chain="半導體：IC/晶圓製造") → row[9]=="'半導體業"、row[10]=="'半導體：IC/晶圓製造"；`row_to_trade` 讀回相同）、`test_nine_column_header_is_extended`（MemoryStore([BASE_HEADER]) → ensure_header 後第一列 == HEADER）、`test_custom_column_j_is_not_overwritten`（BASE_HEADER + ["心得"] → raise ValueError、第一列不變）、`test_formula_like_industry_is_text`（industry="=x" → row[9]=="'=x"）、`test_industry_map_follows_research_rules`（2330 半導體業＋電子工業 → 半導體業；「其他電子類」→「其他電子業」；同代碼兩個日期取新的；0050 只有「ETF」→「ETF」；同日「其他」與「光電業」→ 光電業；上市櫃列優先於非上市櫃）。
- [ ] **Step 2: 執行確認失敗**。
- [ ] **Step 3: 實作**（`industry_map` 用 dict 實作，不引入 pandas；常數與研究相同並註明出處）。更新既有測試中寫死 9 欄的期望值。
- [ ] **Step 4: 執行** `cd training_app && python -m unittest discover -s tests -p 'test_*.py'` → 全過。
- [ ] **Step 5: Commit**。

### Task 3: 帳本：買入帶產業、補空白產業、檢視資料

**Files:**
- Modify: `training_app/sim/ledger.py`
- Test: `training_app/tests/test_sim_ledger.py`

**Interfaces:**
- Consumes: Task 2 的 Trade 欄位與 11 欄 row。
- Produces: `buy(store, code, name, tags, note, now, bars=None, industry="", chain="") -> Trade`；`IND_COL = 9`；`fill_industry(store, today: str, lookup) -> int`（lookup(code) -> tuple[str, str]；只處理非 locked 且 industry、chain 都空白的列；查得到任一個才 `update_range(row, IND_COL, trade_to_row(t)[IND_COL:])`；回傳寫入筆數）；`trade_views` 每筆加 `"industry"`、`"chain"`。

- [ ] **Step 1: 寫失敗測試**：`test_buy_writes_industry`、`test_fill_industry_fills_blank_rows_only`（一列空白、一列已有 → 只寫空白那列，回傳 1；第二次呼叫回傳 0）、`test_fill_industry_skips_unknown_and_locked`（lookup 回 ("","") → 回傳 0、不寫；locked 列不寫）、`test_sell_and_refresh_keep_industry`（買入帶產業 → 補價、賣出後 J/K 不變）、`test_views_carry_industry`。
- [ ] **Step 2: 執行確認失敗**。
- [ ] **Step 3: 實作**。
- [ ] **Step 4: 執行全部測試** → 全過。
- [ ] **Step 5: Commit**。

### Task 4: 頁面、fill job、元件顯示與依產業統計

**Files:**
- Modify: `training_app/sim_page.py`、`training_app/sim/fill_job.py`、`training_app/sim/component/index.html`
- Test: `training_app/tests/test_sim_fill_job.py`

**Interfaces:**
- Consumes: `prices.fetch_stock_info`、`chains.load_chains`、`ledger.buy(..., industry, chain)`、`ledger.fill_industry`、`sheet.ensure_header`、`BASE_HEADER`。
- Produces（元件 args）：`industries: {code: 產業}`（推送名單＋焦點個股），trades 每筆 `industry`、`chain`。

- [ ] **Step 1: 寫失敗測試**（fill job）：`test_fill_job_extends_nine_column_header_and_fills_industry`（假 services 的 9 欄表、一筆待開盤 → 執行後表頭 11 欄、J 欄是假 info 的產業、輸出含「產業 1 筆」）、`test_fill_job_still_skips_old_four_column_sheet`。
- [ ] **Step 2: 執行確認失敗**。
- [ ] **Step 3: 實作 fill job**：表頭前 9 欄符合 → `ensure_header(store)`（9→11；J/K 有別的內容會 raise → 印失敗、跳過）→ `refresh_prices` → `fill_industry`；印「{name}：補 N 筆價格、M 筆產業」。info 與 chains 各載入一次（`fetch_stock_info(token)`、`load_chains()`）。
- [ ] **Step 4: 頁面**：`get_info()`（取代 `get_names`，cache 6 小時、FailGate）、`get_chains()`（cache_data 1 天）；買入傳 industry/chain；重讀時（fresh）有空白產業就 `fill_industry`，寫了就重讀；`industries` 傳給元件。
- [ ] **Step 5: 元件**：今日訊號、模擬庫存、已出場標題的標籤列加灰色產業標籤（`tag o`）；已出場 KPI 下方加 `<details>` 「依產業（N 類）」預設收合，每類一行：產業、筆數、勝率、平均報酬率（只算已出場且有報酬率者，依筆數多到少）。
- [ ] **Step 6: 驗證**：全部單元測試、`python -m compileall -q training_app`、`/usr/bin/python3.11 -m compileall -q training_app/sim`；Playwright 種子資料流程（示範模式）：買入後庫存標題有產業標籤、已出場「依產業」展開正確；淺色／深色、iPad 直放／手機各截一張。
- [ ] **Step 7: Commit**。

### Task 5: 文件

**Files:**
- Modify: `training_app/SIM_TRADING_SETUP_ZH.md`（說明 J/K 欄與每週更新）、`README.md` 模擬下單段落一行。

- [ ] **Step 1: 更新文件**，**Step 2: Commit**。

## 收尾

- 全部測試、`pytest research_v2/shadow`、`tests/test_scanner_market_closure.py` → 全過；受保護路徑無 diff（`git diff 03dcfae -- pattern_scanner_stage1_integrated.py research_v2 snapshots laoyu_signals` 為空）。
- 一位獨立審查者審整個分支；Critical/Important 一輪修正。
- Jay 已授權完成後合併到 main；合併後確認 15:40 fill job 輸出。
