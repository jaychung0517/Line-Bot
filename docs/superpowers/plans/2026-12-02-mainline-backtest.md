# 主線大型回測 V2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 2016–2026 全市場爆量紅 K 事件上，計算全部特徵與約 36 種出場的逐筆淨報酬 %，完成方案 A（規則組合）與方案 C（滾動機器學習）研究報告。

**Architecture:** `research_v2/mainline/` 下分模組：事件 → 特徵 → 產業熱度 → 出場模擬 → 共同產出（events_features.parquet、trades.parquet）→ 指標 → A 研究 → C 研究。每個模組是純函式加合成資料單元測試；大檔產出放 scratchpad／artifact，不提交。

**Tech Stack:** Python 3.13、pandas 3、numpy 2、pyarrow、pytest、lightgbm、shap。

**Spec:** `docs/superpowers/specs/2026-12-02-mainline-backtest-design.md`

## Global Constraints

- 績效一律逐筆淨報酬 %；R 不參與任何彙總或排名。
- 特徵時點：型態 T−1；位階／大盤 T−1 與 T 各一份；熱度只用 T−1；跳空為 T+1 開。不得讀取標記時點之後的列。
- 事件：紅 K、量 ≥2× 任一分母（T−1、T−5..T−1 均、T−60..T−1 均，分母不含 T、0 不算）、T−5..T−1 均量 ≥1,000,000 股、V2 觀察窗乾淨、T 前 ≥252 根。
- 主要統計只用 `first_in_20d`，排除 `censored`。
- 成本：主情境手續費 0.1425%×0.28 買賣各一次、證交稅 0.3%；保守情境手續費 0.1425% 全額＋買賣各 1 tick 滑價。不計最低手續費。
- 進場 T+1 開盤；開盤 ≥ 漲停價、T+1 無成交則不成交。最長持有 40 交易日，第 40 日收盤平倉。
- 期間：訓練 2016–2022、驗證 2023–2024、保留 2025-01～2026-11（只看一次）。
- 授權衍生逐筆資料不提交 GitHub；只提交程式、測試、彙總報告。
- 不修改正式掃描器、LINE、Kronos、Secrets、正式排程。

## Review Focus

1. 特徵在 252 根暖機期內遇到 V2 旗標列（零價、興櫃價）→ 該列價格視為 NaN，不可把 0 當最低價。測試在 Task 2。
2. 持有期間跨除權息日 → 報酬以還原後價格計算，不可出現假的跌破停損。測試在 Task 4。
3. 持有期間遇跌停一價到底（H==L 且為跌停價）→ 不可賣出，順延。測試在 Task 4。
4. 產業內有效股票 <5 檔或缺 T−61..T−2 資料 → 熱度 `UNKNOWN`，不可補 0。測試在 Task 3。
5. 同日停損與目標都觸及 → 視為停損。測試在 Task 4。

---

### Task 1: 事件表

**Files:**
- Create: `research_v2/mainline/__init__.py`、`research_v2/mainline/events.py`
- Test: `research_v2/mainline/test_events.py`

**Interfaces:**
- Consumes: `research_v2.qa_rules.flag_rows(df, calendar, actions)`、`research_v2.qa_rules.events(df)`、`research_v2.gallery.load_prices`
- Produces:
  - `load_panel(data_dir: Path, factors: Path) -> pd.DataFrame`：普通股日 K + `factor` + 7 個旗標欄 + `any_flag`，依 (code,date) 排序。
  - `build_events(panel: pd.DataFrame, calendar: list[str]) -> pd.DataFrame`：欄位 `code, date, row(int, panel 列號), year, r_prev1, r_avg5, r_avg60, ratio_max, ratio_bucket('2-3'|'3-5'|'5+'), liquid, clean, warm252, first_in_20d, censored`。
  - `load_industry(info_json: Path) -> pd.DataFrame`：`code, industry, market('twse'|'tpex')`，每股一列（多列時取最新 date 且排除 ETF/存託類）。

- [ ] **Step 1: 寫失敗測試** `test_ratio_denominators_exclude_T`（量序列 61 根 1,000,000，第 62 根 3,000,000 → r_prev1=r_avg5=r_avg60=3.0）、`test_first_in_20d`（兩事件相隔 10 列 → 第二筆 False；相隔 21 列 → True）、`test_censored_when_no_T_plus_40`、`test_warm252_false_before_252_bars`。
- [ ] **Step 2: 跑測試確認失敗** `python -m pytest research_v2/mainline/test_events.py -v` → FAIL（module not found）
- [ ] **Step 3: 實作** 重用 `qa_rules.events` 的爆量與 clean 判定，另外算三個倍率欄；`first_in_20d` 以同股前一筆事件的列號差 >20 判定（以全部爆量事件計，不只 liquid）。
- [ ] **Step 4: 跑測試確認通過**
- [ ] **Step 5: Commit** `feat(mainline): 爆量事件表`

### Task 2: 個股與大盤特徵

**Files:**
- Create: `research_v2/mainline/features.py`
- Test: `research_v2/mainline/test_features.py`

**Interfaces:**
- Consumes: Task 1 `load_panel`、`build_events` 輸出
- Produces:
  - `pit_adjusted(panel) -> pd.DataFrame`：增加 `a_open,a_high,a_low,a_close,a_volume`。每個事件日 T 的特徵使用「只還原 ≤T 已發生公司行動」的價格；實作方式：全期向後還原價 ÷ 累積係數到 T 的比值不影響比率型特徵，因此比率特徵（乖離、漲幅、位階）直接用全期向後還原價計算即等價。旗標列（F_ZERO_PRICE、F_OHLC、F_OFF_TICK、F_EMERGING、F_NO_TRADE）的價格設 NaN。成交量只對面額變更／分割／減資做股數還原。
  - `stock_features(adj, events) -> pd.DataFrame`：以 `row` 對齊，欄位：7 個型態（名稱同 `PRE_VOLUME_PATTERN_SPEC.md`）＋`ath`＋`pattern_none`；`t_ret, t_body_ratio, t_close_pos`；`dev_ema{20,21,23}_{tm1,t}`、`ema20_slope5_{tm1,t}`、`pos252_{tm1,t}`；`gap_t1`。
  - `market_features(taiex: pd.DataFrame, dates) -> pd.DataFrame`：`mkt_dev_ema{20,21,23}_{tm1,t}`、`mkt_slope5_{tm1,t}`、`mkt_regime_{tm1,t}`（'bull'|'bear'|'range'：收盤>EMA20 且斜率>0 為 bull；收盤<EMA20 且斜率<0 為 bear）。
  - `bucketize(df) -> pd.DataFrame`：依 spec §4.3 分段點新增 `*_b` 欄。

- [ ] **Step 1: 寫失敗測試**
  - `test_no_lookahead`：隨機合成 400 根股票；計算事件 i 的特徵；把 i+1 之後的價格全部乘 3 → 所有 `_tm1`、`_t`、型態欄不變；`gap_t1` 改變。
  - `test_zero_price_rows_ignored_in_pos252`：252 根中插入一列 0 價（F_ZERO_PRICE）→ `pos252` 與無該列時相同（不以 0 為最低）。
  - `test_spring_reclaim_rule`、`test_prior_20d_breakout_rule`、`test_bullish_fvg_rule`：各用一組手工序列對照 spec 表格的定義。
  - `test_market_regime`：遞增指數 → 'bull'；遞減 → 'bear'。
- [ ] **Step 2: 跑測試確認失敗**
- [ ] **Step 3: 實作** 型態依 `research_backtest/PRE_VOLUME_PATTERN_SPEC.md` 的 T−1 規則；`ath` = T−1 收盤 > 該股資料中 T−1 之前全部最高價且至少 500 根。EMA 用 `ewm(span=n, adjust=False)`。大盤用 `supplementary/finmind_TaiwanStockPrice_TAIEX.json` 的 close（2015 年資料作暖機）。
- [ ] **Step 4: 跑測試確認通過**
- [ ] **Step 5: Commit** `feat(mainline): 個股位階、型態與大盤狀態特徵`

### Task 3: 產業熱度 A／B／C

**Files:**
- Create: `research_v2/mainline/heat.py`
- Test: `research_v2/mainline/test_heat.py`

**Interfaces:**
- Consumes: Task 1 `load_panel`（需 `money` 欄，於 `load_panel` 讀入）、`load_industry`、`build_events`
- Produces: `industry_heat(panel, industry, all_events) -> pd.DataFrame`，以 (industry, market, date) 為鍵，欄位 `heat_a`（S(T−1)/median S(T−61..T−2)）、`heat_b_vw`、`heat_b_ew`（產業 20 日漲幅 − 大盤 20 日漲幅，截至 T−1）、`heat_c_n`（T−5..T−1 同產業爆量紅 K 家數）、`heat_c_ratio`；`attach_heat(events, heat) -> events`，並加 `heat_a_b`（<0.8/0.8–1.2/1.2–1.5/≥1.5/UNKNOWN）、`heat_b_b`（全期五分位）、`heat_c_b`（0/1/2–3/≥4）。
  事件日 T 取用的是「T 的前一交易日」那列熱度。

- [ ] **Step 1: 寫失敗測試** `test_heat_a_uses_tm1_only`（T 日產業成交值暴增 → T 的 heat_a 不變）、`test_unknown_when_lt5_members`、`test_heat_c_counts_window_tm5_tm1`（T−6 的事件不算、T−1 的算、T 當日的不算）。
- [ ] **Step 2: 跑測試確認失敗**
- [ ] **Step 3: 實作** 占比分母為同市場全部普通股有效成交值；熱度 A 需 T−61..T−1 連續有值。
- [ ] **Step 4: 跑測試確認通過**
- [ ] **Step 5: Commit** `feat(mainline): 產業熱度三定義`

### Task 4: 出場模擬引擎

**Files:**
- Create: `research_v2/mainline/exits.py`
- Test: `research_v2/mainline/test_exits.py`

**Interfaces:**
- Consumes: Task 2 還原後 OHLC 陣列；`research_v2.labels.label_event` 的結構停損邏輯（錨點、ATR、R0）與 `research_backtest.v13_wave_target_then_ema.simulate`（E 系列）。
- Produces:
  - `EXIT_IDS: list[str]`（36 個）：`H1,H3,H5,H10,H20`；`EMA5X,EMA10X,EMA20X`；`SL{5,7,10}_TP{10,15,20,NONE}`（12）；`TS3_EMA5X,TS3_EMA10X,TS3_SL7_TP15`；`E0_EMA5…E3_EMA10`（8）＋`E4_NONE`；`RT1.5,RT2,RT3`；`PWH`。
  - `Costs(fee: float, tax: float, slip_ticks: int)`；`COST_MAIN = Costs(0.001425*0.28, 0.003, 0)`、`COST_CONS = Costs(0.001425, 0.003, 1)`。
  - `entry_status(O, H, L, C, i, prev_close) -> str`：'OK'|'LIMIT_UP_OPEN'|'NO_TRADE'。
  - `simulate_all(O, H, L, C, i, costs) -> list[dict]`：每個 exit_id 一個 dict：`exit_id, status, net_pct, days, reason, mfe_pct, mae_pct`。i 為事件 T 的索引，陣列已換成進場日口徑且含 T+1..T+40。
  - 規則：停損／目標觸發順序為 開盤≤停損→開盤價；開盤≥目標→開盤價；低≤停損→停損價；高≥目標→目標價（同日皆觸及取停損）。均線出場：收盤 < EMA → 次日開盤。跌停一價到底（H==L 且 ≤ 跌停價）無法賣出，順延下一個可成交日。時間停損：第 3 日收盤 ≤ 進場價 → 第 4 日開盤出場。E 系列淨報酬 % = 用 simulate 的逐筆成交紀錄換算（不經 R）；RT/PWH 用結構停損。
- [ ] **Step 1: 寫失敗測試**
  - `test_fixed_hold_net_pct`：進場 100、T+5 收 110 → H5 主情境 net_pct ≈ (110×(1−0.000399−0.003) − 100×1.000399)/(100×1.000399)×100。
  - `test_gap_through_stop_fills_at_open`：SL7 停損 93、某日開 90 → 以 90 成交。
  - `test_same_day_stop_and_target_is_stop`。
  - `test_limit_down_locked_defers_exit`。
  - `test_ex_dividend_no_false_stop`：未還原價除息跌 8%，還原後不觸發 SL7。
  - `test_time_stop_day4_open`。
  - `test_conservative_costs_lower`：COST_CONS 的 net_pct < COST_MAIN。
  - `test_entry_limit_up_open_no_fill`。
- [ ] **Step 2: 跑測試確認失敗**
- [ ] **Step 3: 實作**（E 系列包裝既有 `simulate`，其餘以 numpy 逐日迴圈）
- [ ] **Step 4: 跑測試確認通過**
- [ ] **Step 5: Commit** `feat(mainline): 36 種出場模擬與成本`

### Task 5: 全量建置

**Files:**
- Create: `research_v2/mainline/build.py`
- Test: `research_v2/mainline/test_build.py`

**Interfaces:**
- Consumes: Task 1–4
- Produces: CLI `python -m research_v2.mainline.build --data DIR --factors research_v2/data/adj_factors.parquet --out DIR [--limit N] [--jobs N]`；輸出 `events_features.parquet`（每事件一列，含 entry_status）與 `trades.parquet`（`code,date,year,exit_id,cost,status,net_pct,days,reason,mfe_pct,mae_pct`）、`build_manifest.json`（輸入 SHA、筆數、版本）。以股票為單位多程序平行。

- [ ] **Step 1: 寫失敗測試** `test_build_end_to_end_synthetic`：3 檔合成股票 → 兩個輸出檔存在、trades 筆數 = 進場成功事件數 × 36 × 2 成本。
- [ ] **Step 2–4: 實作並通過**
- [ ] **Step 5: 全量執行**：`--limit 2000` 試跑檢查分布合理（H5 平均落在 ±3% 內、無 NaN net_pct 於 status=OK），再跑全量；記錄事件數應接近 V2 報告的 150,070 筆乾淨流動性事件（扣除 warm252 與 censored 後較少）。
- [ ] **Step 6: Commit** `feat(mainline): 全量建置流程`（不提交 parquet）

### Task 6: 指標

**Files:**
- Create: `research_v2/mainline/metrics.py`
- Test: `research_v2/mainline/test_metrics.py`

**Interfaces:**
- Produces: `summarize(trades: pd.DataFrame, seed=0) -> dict`，鍵：`n, n_codes, n_dates, mean, median, win_rate, profit_factor, avg_days, mean_drop_top5, mean_drop_top10, trim5_both, by_year{year:{n,mean,median}}, pos_year_ratio, worst_year_mean, monthly_max_dd, max_losing_months, ci95_date_cluster(lo,hi), top_year_share, top5_codes_share`；`passes(summary, pos_years: float, worst_year: float) -> bool`（含硬門檻 mean_drop_top5 > 0）。
- [ ] **Step 1: 寫失敗測試** `test_drop_top5`（1..100 → 刪前 5 筆後平均 = mean(1..95)）、`test_trim5_both`、`test_monthly_dd`（月平均序列 [+2,−3,−1,+4] → 累加最大回落 4）、`test_profit_factor`、`test_passes_requires_drop_top5_positive`。
- [ ] **Step 2–4: 實作並通過**（bootstrap 以交易日期為群抽樣 1,000 次）
- [ ] **Step 5: Commit** `feat(mainline): 逐筆績效與穩定性指標`

### Task 7: 方案 A 研究與報告

**Files:**
- Create: `research_v2/mainline/study_a.py`、`research_v2/reports/mainline_a_YYYYMMDD.md`（產出）
- Test: `research_v2/mainline/test_study_a.py`

**Interfaces:**
- Consumes: Task 5 輸出、Task 6 `summarize/passes`
- Produces: CLI `python -m research_v2.mainline.study_a --build DIR --out DIR --stage train|validate|holdout`。
  - 因子集合（皆用 `_b` 分段欄）：型態（8 個布林各自為因子，取 True）、`ratio_bucket`、`pos252_t_b`、`dev_ema20_t_b`、`ema20_slope5_t_b`、`mkt_regime_tm1`、`mkt_dev_ema20_tm1_b`、`heat_a_b`、`heat_b_b`、`heat_c_b`、`gap_t1_b`。
  - 篩選：train 期每組 n ≥100 且 n_dates ≥30；2～4 因子組合 × 36 出場，主成本情境。
  - 隨機基準：對每個 n，從同年份分布等比例抽樣 1,000 次，取分數（mean_drop_top5）第 95 百分位；真實組合須高於它。
  - 輸出：基準表、單因子增量表、通過組合清單（每組門檻：pos_year 0.6/0.7/0.8 × worst_year 0/−1/−2）、測試組合總數；validate／holdout 階段只讀取 train 階段凍結的 `selected_train.json`。
- [ ] **Step 1: 寫失敗測試** `test_combo_min_sample_filter`、`test_validate_reads_frozen_selection_only`（validate 階段不得產生新組合）、`test_random_null_monotone`（n 越小第 95 百分位越高）。
- [ ] **Step 2–4: 實作並通過**
- [ ] **Step 5: 執行 train → validate**，寫繁中報告（含已知限制、測試組合數、隨機基準）；提交報告。
- [ ] **Step 6: 停下，向使用者報告 train／validate 結果，取得同意後才跑 holdout。**
- [ ] **Step 7: Commit** `feat(mainline): 方案 A 規則組合研究`

### Task 8: 方案 C 滾動機器學習

**Files:**
- Create: `research_v2/mainline/generic_features.py`、`research_v2/mainline/study_c.py`
- Test: `research_v2/mainline/test_study_c.py`

**Interfaces:**
- Consumes: Task 2 還原價、Task 5 輸出、Task 6 `summarize`
- Produces:
  - `generic_features(adj, events) -> pd.DataFrame`：`ret_{1,3,5,10,20,60}`、`vol_ratio_10_60`、`atr_pct14`、`vma_5_20`、`vma_20_60`、`dist_hi_{20,60,120,252}`、`dist_lo_{20,60,120,252}`、`ema_gap_{5_10,10_20,20_60}`、`up_days10`、`avg_body10`、`upper_wick10`、`lower_wick10`（皆 ≤T）。
  - CLI `python -m research_v2.mainline.study_c --build DIR --out DIR --exits <A 階段代表出場清單>`：每年 Y=2019..2026，訓練資料 date ≤ (Y 年第一個交易日往前 40 個交易日)，LightGBM 迴歸 net_pct 與分類 net_pct>0；輸出每年預測前 10%／20% 的 `summarize`、與全部事件基準比較、每年 SHAP 前 15 特徵。
- [ ] **Step 1: 寫失敗測試** `test_walk_forward_embargo`（訓練集最大日期 < 預測年第一日往前 40 交易日）、`test_generic_features_no_lookahead`（同 Task 2 作法）。
- [ ] **Step 2–4: 實作並通過**
- [ ] **Step 5: 執行並寫繁中報告**（與 A 比較；註明 2025–2026 已於 A 看過）
- [ ] **Step 6: Commit** `feat(mainline): 方案 C 滾動機器學習研究`
