# 影子掃描 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每個交易日盤後，用正式選股程式的資料管線掃描 R1C1／R2A／R2B，記錄訊號並追蹤後續報酬，結果存 `shadow-signals` 分支與 Drive。

**Architecture:** `research_v2/shadow/`：`rules.py`（訊號判斷，重用 `research_v2/mainline` 特徵函式）、`track.py`（進場與出場追蹤，重用 `exits._path`／`entry_price`）、`store.py`（CSV 狀態、摘要）、`data.py`（正式管線轉接）、`drive.py`（上傳）、`run.py`（主程式）。新 workflow `shadow_scan.yml`。

**Tech Stack:** Python 3.11、pandas 2.x（正式環境版本）、yfinance、requests、google-api-python-client。

**Spec:** `docs/superpowers/specs/2026-12-02-shadow-scan-design.md`

## Global Constraints

- 不改正式選股程式、LINE、Kronos、正式快照與排程；只 import 正式程式的資料函式。
- 規則（與研究定義一致，分段為左開右閉）：
  - 共同前提：爆量紅 K（量 ≥ 前 1 日、前 5 日均、前 60 日均任一 2 倍，分母不含當日）、前 5 日均量 ≥ 1,000,000 股、有效暖機 ≥252 根、同股 20 日內首次（以流動性事件計）、T−80～T 無資料旗標。
  - R1C1：252 日位階 > 80、5 < EMA20 乖離 ≤ 10、EMA20 五日斜率 > 2；T+1 開盤 ≤ T 收盤才以開盤價進場（開盤漲停不進）；停損 −10%、停利 +20%、最長 40 日。
  - R2A：T−1 加權指數 20 日漲幅 ≤ −5、EMA20 五日斜率 ≤ −2；T 收盤限價；持有 30 日（最長 60）。
  - R2B：T−1 大盤空頭、EMA20 乖離 ≤ −5；T 收盤限價；持有 30 日。
- 成本：主成本與保守成本（同研究）。
- 基準：同期加權指數、同期等權全市場（由當日掃描股票池的還原收盤計算）。
- 首次執行補跑 2026-11-14 之後的交易日；之後每天只處理新日期，重跑同一天不重複寫入。
- 資料覆蓋率 < 80% 或非交易日：不產生訊號，只寫執行紀錄。

## Review Focus

1. 同一天重跑（手動補觸發）→ 不得重複新增訊號。測試在 Task 3。
2. 訊號隔天停牌／沒有 T+1 資料 → 狀態維持「等待」，不可誤判為未成交。測試在 Task 2。
3. 正式管線歷史資料只有約 2 年（≈490 根）→ 暖機 252 根足夠；不足者不產生訊號。測試在 Task 1。
4. 加權指數當日資料取不到 → 該日 R2A／R2B 不判斷並記錄原因，R1C1 照常。測試在 Task 1。
5. 除息造成原始價跳空 → 追蹤報酬用還原價（以 yfinance Adj Close 比例還原；無則用原始價並註記）。測試在 Task 2。

---

### Task 1: 規則判斷 `rules.py`
- Produces: `frames_to_panel(frames: dict[str, pd.DataFrame]) -> pd.DataFrame`（code,date,open,high,low,close,volume,money,factor）；`signals_asof(panel, taiex: pd.DataFrame | None, asof: str) -> pd.DataFrame`（rule, code, date, t_close, pos252, dev_ema20, slope5, mkt_ret20_tm1, mkt_regime_tm1, note）。
- 測試：植入符合 R1C1／R2A／R2B 的合成股票各一檔與不符合者 → 只回傳對的規則；暖機不足不回傳；taiex=None 時只有 R1C1。

### Task 2: 部位追蹤 `track.py`
- Produces: `update_positions(signals: pd.DataFrame, panel: pd.DataFrame, taiex, ew) -> pd.DataFrame`，每筆訊號一列：status（PENDING／NO_ENTRY_GAP／NO_FILL／LIMIT_UP／OPEN／CLOSED）、entry_date、entry_price、days、last_date、ret_main、ret_cons、exit_date、exit_price、exit_reason、bench_taiex、bench_ew。
- 測試：R1C1 隔日開高 → NO_ENTRY_GAP；R2 限價盤中觸價 → OPEN 且進場價 = T 收盤；持有滿 30 日 → CLOSED；無 T+1 資料 → PENDING；除息日不誤觸停損（使用還原價）。

### Task 3: 狀態與摘要 `store.py`、主程式 `run.py`
- Produces: `run(provider, out_dir: Path, backfill_from="2026-11-14", today=None) -> dict`；provider 介面：`load() -> (frames, names, taiex, coverage, market_open: bool)`。輸出 `signals.csv`、`positions.csv`、`runs.csv`、`summary.md`。
- 測試：合成 provider 跑兩次同一天 → signals 不重複；跨兩天 → 第二天只新增新日期；覆蓋率 < 0.8 → 無訊號、runs 記錄原因。

### Task 4: 正式管線轉接 `data.py`、Drive `drive.py`、workflow
- `data.ProductionProvider`：`fetch_universe` → `load_history`（快取）→ `fetch_realtime`＋`merge_today`；加權指數用 yfinance `^TWII`，失敗改 FinMind TAIEX。
- `drive.upload_files(files, parent_folder_id, subfolder="V2_影子掃描")`：在 app 建立的資料夾下建立／更新同名檔案。
- `.github/workflows/shadow_scan.yml`：週一至週五 07:40 UTC（台灣 15:40）＋手動；checkout main 與 `shadow-signals`（不存在則建立 orphan）；執行；提交推送；上傳 Drive（失敗不影響 GitHub 紀錄）。
- 測試：`drive` 以假 service 測建立與更新；workflow YAML 可解析。
- 本機無法連 Yahoo（429）與證交所程式化存取，整合測試在 Actions 手動觸發一次確認。
