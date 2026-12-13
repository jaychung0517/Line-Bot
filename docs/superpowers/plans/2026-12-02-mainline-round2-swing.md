# 主線第二輪：聚焦波段 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 以逐年滾動選規則檢驗 2～3 條件的波段規則（含限價進場、新波段出場、方案 C 因素轉成的明確條件），產出新版條件卡。

**Architecture:** 延用 `research_v2/mainline/`。先修第一輪審閱指出的方法問題（型態視窗、刪前 5%、熱度 B），再擴充出場（最長 60 日、新出場、限價進場）與新因子，建置 `round2/` 產出，最後新增 `study_r2.py` 做逐年滾動選擇並產生條件卡報告。

**Tech Stack:** Python 3.13、pandas 3、numpy 2、pyarrow、pytest。

**Spec:** `docs/superpowers/specs/2026-12-02-mainline-round2-swing-design.md`（底層沿用 `2026-12-02-mainline-backtest-design.md`）

## Global Constraints

- 逐筆淨報酬 %；R 不參與彙總。篩選一律用保守成本（`COST_CONS`）；報告同時列主成本與保守成本。
- 組合限 2～3 個因子。新因子用固定整數界線（規格 §4 表）。
- 逐年滾動：檢驗年 Y = 2020…2026；訓練資料為事件日 < （Y 第一個交易日往前 60 個交易日）。
- 入選標準：刪前 5%（無條件進位）後 > 0、≥4 個有效年份（各 ≥10 筆）、贏過依出場有效交易、以月為區塊抽樣的隨機基準 p99、正報酬年 ≥60%、最差年 ≥ −2%。
- 最長持有 60 個交易日；右設限改為「無 T+60」。
- 波段出場清單：H20、H30、H40、EMA20X、TRAIL10、TRAIL15、SL10_TP20、SL10_TPNONE、SL10_TP30、HALF20_EMA20、ATR_TRAIL。進場：OPEN、LIMIT_TC。
- 第一輪產出與報告不覆蓋；第二輪輸出放 `round2` 目錄、報告檔名含 `r2`。
- 不改正式掃描器、LINE、Kronos、Secrets、排程。

## Review Focus

1. T+41～T+60 可能有資料問題列（價格 NaN，V2 乾淨視窗只到 T+40）→ 當日視為無法成交、順延，不可用 NaN 計算報酬。測試在 Task 2。
2. LIMIT_TC：開盤高於 T 收盤但盤中最低剛好等於 T 收盤 → 以 T 收盤成交。測試在 Task 2。
3. HALF20_EMA20：同一天先觸 +20% 又跌破停損 → 依「同日停損優先」只計停損。測試在 Task 2。
4. 滾動某年訓練期沒有任何組合入選 → 該年記為「無入選」，不可報錯或跳過不記。測試在 Task 4。
5. 新因子缺值（暖機不足）→ 分段為 NA 並排除在組合之外。測試在 Task 3。

---

### Task 1: 第一輪審閱修正（型態視窗、刪前 5%、熱度 B）

**Files:** Modify `research_v2/mainline/features.py`、`metrics.py`、`study_a.py`（screen）、`heat.py`；Test：對應 `test_*.py`

**Interfaces:**
- Produces: `metrics._drop_top(v, p)` 改用 `ceil`；`study_a.screen` 的 `drop5` 同；`features._bar_level` 長視窗 rolling 的 `min_periods = ceil(0.9 * n)`；`heat.industry_heat` 的 B 改用原始收盤報酬（`close/prev_close − 1`，|報酬| > 10.5% 視為缺值）。
- 既有 `events.build_events` 的 `warm252` 改為「有效列（非旗標列）≥252」。

- [ ] Step 1: 失敗測試
  - `test_drop_top5_ceil`：n=30 的 1..30 → 刪 2 筆（ceil(1.5)=2），平均 = mean(1..28)。
  - `test_pattern_survives_one_flag_row`：`prior_52w_breakout` 成立的序列，在 T−150 插入一列無成交（F_NO_TRADE）→ 仍為 True。
  - `test_heat_b_uses_price_return`：產業成員在某日除息 5%（factor 0.95）→ heat_b 當日產業報酬反映 −5% 價格變動（與價格指數一致）。
  - `test_warm252_counts_valid_rows`：前 300 列中 100 列為興櫃旗標 → 第 300 列事件 `warm252` 為 False。
- [ ] Step 2: 跑測試確認失敗：`python -m pytest research_v2/mainline -q`
- [ ] Step 3: 實作
- [ ] Step 4: 全部測試通過（第一輪既有測試若因定義改變需調整，於 ledger 記錄）
- [ ] Step 5: Commit `fix(mainline): 第一輪審閱的方法修正`

### Task 2: 出場與進場擴充

**Files:** Modify `research_v2/mainline/exits.py`；Test `test_exits.py`

**Interfaces:**
- Produces:
  - `SWING_IDS: list[str]`（11 個，見 Global Constraints）。
  - `entry_price(O, H, L, C, i, mode: str) -> tuple[str, float | None]`：mode ∈ {"OPEN","LIMIT_TC"}；回傳 (status, price)。OPEN 同第一輪 `entry_status`；LIMIT_TC：O[i+1] ≤ C[i] → O[i+1]；否則 L[i+1] ≤ C[i] → C[i]；否則 ("NO_FILL", None)；開盤漲停一樣 "LIMIT_UP_OPEN"。
  - `simulate_swing(O, H, L, C, i, costs, tick, entry: float, max_hold: int = 60) -> list[dict]`：對 SWING_IDS 每個回傳與 `simulate_all` 同欄位的 dict。LIMIT_TC 以 T 收盤成交時，當日（k=1）仍要檢查停損／停利，但開盤價不參與（成交在開盤之後）。
  - `_run` 增加參數 `entry: float`、`max_hold: int`；遇到價格為 NaN 的日子視為無法成交、順延。
  - 新出場定義（規格 §6）：TRAIL10/15 以進場後最高收盤 ×(1−0.10/0.15) 為收盤判斷線，跌破次日開盤出場；SL10_TP30；HALF20_EMA20（停損 −10%，+20% 賣一半，餘下收盤 < EMA20 次日開盤出場）；ATR_TRAIL（初始停損 entry − 2×ATR14_T；收盤 < 最高收盤 − 3×ATR14_T 次日開盤出場，停損價取兩者較高者）。
- [ ] Step 1: 失敗測試
  - `test_swing_ids`：11 個、不重複。
  - `test_limit_tc_fills_at_tclose_when_low_touches`：T 收 100、T+1 開 102、低 100 → ("OK", 100)。
  - `test_limit_tc_no_fill`：開 102、低 100.5 → "NO_FILL"。
  - `test_limit_tc_open_below`：開 99 → ("OK", 99)。
  - `test_h40_and_max_hold_60`：平盤序列 → H40 days=40；SL10_TPNONE 為 MAX_HOLD days=60。
  - `test_trail10`：漲到收盤 130 後回落收 116 → 次日開盤出場。
  - `test_half20_same_day_stop_first`：同日高觸 +20%、低觸 −10% → 全部以停損計。
  - `test_half20_partial_then_ema`：先 +20% 賣一半，之後跌破 EMA20 出場 → net = 0.5×(+20% 部分) + 0.5×（出場價）扣成本。
  - `test_nan_day_defers_exit`：T+45 價格 NaN 且當天應觸發 H… → 順延到下一個有效日。
- [ ] Step 2–4: 實作並通過
- [ ] Step 5: Commit `feat(mainline): 波段出場與限價進場`

### Task 3: 新因子與第二輪建置

**Files:** Create `research_v2/mainline/build_r2.py`；Modify `features.py`（`bucketize_r2`）；Test `test_build_r2.py`

**Interfaces:**
- Consumes: Task 1–2；`generic_features.generic_features`；`build.run` 的事件與特徵流程。
- Produces:
  - `bucketize_r2(df) -> df`：新增 `mkt_ret20_tm1_b`（≤−5、−5～0、0～5、>5）、`avg_body10_b`（≤1.5、1.5～2.5、2.5～4、>4）、`atr_pct14_b`（≤3、3～5、5～7、>7）、`vma_20_60_b`（≤0.8、0.8～1.2、1.2～2、>2）、`ret_5_b`（≤0、0～5、5～10、>10）；缺值為 "NA"。
  - CLI `python -m research_v2.mainline.build_r2 --data DIR --out DIR [--limit N] [--jobs N]` → `events_r2.parquet`（含 `censored60`）、`trades_r2.parquet`（欄位 `ev_id, entry, cost, exit_id, status, net_pct, days, reason, mfe_pct, mae_pct`，另 `entry_px_vs_tclose`）。
- [ ] Step 1: 失敗測試 `test_build_r2_synthetic`：3 檔合成股 → trades 列數 = Σ(每事件成交的進場方式數) × 11 × 2；`set(entry) == {"OPEN","LIMIT_TC"}`；新分段欄存在；`test_bucketize_r2_na`：缺值 → "NA"。
- [ ] Step 2–4: 實作並通過
- [ ] Step 5: 全量建置（背景），檢查：進場成功數 OPEN vs LIMIT_TC、無 NaN net_pct（status=OK）。
- [ ] Step 6: Commit `feat(mainline): 第二輪建置（新因子、限價進場、波段出場）`

### Task 4: 逐年滾動選規則研究

**Files:** Create `research_v2/mainline/study_r2.py`；Test `test_study_r2.py`

**Interfaces:**
- Consumes: Task 3 輸出、`study_a._levels`（因子分段遮罩）、`study_a.screen`、`metrics.summarize`。
- Produces:
  - `FACTORS_R2`：第一輪 `FACTORS` ＋ 五個新因子（中文名：大盤20日漲幅、K棒實體、波動度、量能趨勢、5日漲幅）；`PATTERNS` 同第一輪。
  - `block_null(net_col: np.ndarray, months: np.ndarray, sizes, reps=500, q=99, seed=0) -> dict[size, thr]`：對單一出場的有效交易，以「月」為區塊抽樣，抽到累積筆數 ≥ size 為止。
  - `select_fold(ev, net, train_mask, ...) -> pd.DataFrame`：2～3 因子組合 × 每欄（entry × exit），保守成本，套 Global Constraints 的入選標準。
  - `run(ev, nets: dict[(entry,cost)] -> ndarray, out) -> (folds: DataFrame, oos: DataFrame)`：每 Y 記錄入選規則與其 Y 年表現（主成本與保守成本）；另記同 Y 年、同出場的對照組（訓練未入選，每出場抽 150）。
  - 規則鍵 = `combo | entry | exit_id`；`freq` = 7 次中被選中的次數。
- [ ] Step 1: 失敗測試
  - `test_fold_embargo_60`：訓練最大日期 < Y 第一交易日往前 60 個交易日。
  - `test_block_null_monotone`：size 100 的門檻 > size 1000。
  - `test_empty_fold_recorded`：無任何組合過關的年份，folds 仍有一列 `n_selected=0`。
  - `test_planted_rule_selected_often`：合成資料中植入有效條件 → 該規則 freq ≥ 5。
- [ ] Step 2–4: 實作並通過
- [ ] Step 5: 全量執行（背景）
- [ ] Step 6: Commit `feat(mainline): 第二輪逐年滾動選規則`

### Task 5: 條件卡報告、PDF、Drive、PR

**Files:** Create `research_v2/mainline/report_r2.py`、`research_v2/reports/mainline_r2_20261202.md`；Modify `cards.py`（加 `entry` 參數、可指定 build 檔名）、README 入口段落

**Interfaces:**
- Produces: `report_r2(folds, oos, ev, nets) -> str`，章節：
  1. 方法與過程揭露（凍結時間、變更紀錄）
  2. 逐年樣本外總表：每年入選數、入選規則在當年的平均與通過率、對照組通過率（依出場分層）
  3. 出場方式比較（滾動樣本外）
  4. 進場方式比較：OPEN vs LIMIT_TC 的成交數、平均、刪前 5%
  5. 新因子單獨效果（全期描述，標明非樣本外）
  6. 入選頻率排行（freq ≥ 4）與每條規則的逐年樣本外表現
  7. 條件卡：freq ≥ 4 且樣本外年份平均為正比例 ≥ 70% 的規則；每張含 條件（白話＋數字）、背後的道理、全期與逐年（主／保守成本）、最大單筆虧損、最差月份、適用與不適用情境
  8. 已知限制
- [ ] Step 1: 失敗測試 `test_report_r2_sections`（合成 folds/oos → 含 8 個章節標題）
- [ ] Step 2–4: 實作並通過
- [ ] Step 5: 產生報告、轉 PDF（同第一輪樣式）上傳 Drive「V2_主線回測報告_PDF」、提交、推送、更新 PR #200 說明
- [ ] Step 6: Commit `docs(mainline): 第二輪報告與條件卡`
