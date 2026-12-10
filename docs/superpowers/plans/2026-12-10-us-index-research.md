# 美股大盤研究 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在新資料夾 `research_us/` 做出美股大盤研究的第一輪（台股參數不動）與第二輪（美股參數＋3 倍）報告。

**Architecture:** 下載原始資料 → 對齊成每個指數一張日資料表 → 算各標的日報酬（槓桿 ETF 上市前模擬、上市後用實際）→ 參數化訊號算曝險 → 曝險換成權重 → 通用 N 標的引擎回測 → 報告。訊號在台股參數下必須和 `index_strategy.compute` 完全一致；引擎在台股資料上必須和 `research_index.engine.simulate` 完全一致。

**Tech Stack:** Python 3、numpy、pandas、pytest。環境沒有 pyarrow，中間檔一律用 CSV（設計寫 parquet，這是實作上的調整）。

**Spec:** `docs/superpowers/specs/2026-12-10-us-index-research-design.md`

## Global Constraints

- 不修改 `research_index/`、`index_strategy.py`、`tests/` 任何既有檔案；可以 import。
- 原始資料不提交 GitHub；原始檔放 `RAW_DIR`（建議 `/tmp/claude-0/s/604852740794/scratchpad/us_raw`），報告提交到 `research_us/reports/`。
- 報告、註解、docstring 用繁體中文，風格比照 `research_index/reports/index_r6_summary_20261203.md`。
- 時點：T 日收盤決定、T+1 日收盤成交、T+2 起吃到新部位報酬；交易之間不再平衡。
- 成本：每次買賣按成交金額 0.05%；1 倍 ETF 股息扣 30% 預扣稅；現金 ＝ max(DTB3 − 0.5, 0)/252；槓桿模擬 ＝ L × r_1x含息 − (L−1)(DTB3＋利差)/252 − 0.91%/252，利差預設 0.5%，用重疊期校正。
- 年化波動用 √252。
- 台股參數：EMA_B 60、BAND 2%、目標波動 20%、上限 1.5、門檻 0.2、多頭 EMA200、波動 20 日、跌幅 25%、確認 EMA20、底部 2 倍。
- 第二輪參數範圍（事先固定）：ema_b 40/60/100/150/200；band 0/1/2/3%；target 15/20/25；cap 1.5/2/3；dd 15/20/25/30；bottom_lever 2/2.5/3。
- 槓桿 ETF 對應：SPX → SSO（2 倍）、UPRO（3 倍）；NDX → QLD、TQQQ。
- 模擬誤差：任一槓桿標的重疊期年度差的方均根 > 5 個百分點 → 停下來回報使用者。

## Review Focus

1. **QQQ 只有 1999-03 起**：Nasdaq 要從 QQQ 第一天開始算訊號，績效從 2000-01-03 起算；各半組合只在兩者都有資料的日期合成——各半函式要用日期交集，不能把 S&P 1993–1999 那段算成一半現金。
2. **實際 ETF 上市第一天沒有前一日價**：拼接時第一天要用模擬報酬，不能出現 NaN 或 0 報酬（比照 `research_index.instruments._actual`）。
3. **FRED 假日／缺值（`.`）**：要前值補，再對齊到美股交易日；美股交易日但 FRED 沒資料的日子也要前值補。
4. **分割跳動**：若某檔 `Close` 有 ±40% 以上單日變動，訊號改用 `Adj_Close`，並在報告記下。
5. **逐年滾動某年沒有任何一組滿 5 年資料**：跳過該年，不要報錯也不要選到 None。

---

### Task 1：下載原始資料

**Files:**
- Create: `research_us/__init__.py`（空）、`research_us/fetch.py`、`research_us/test_fetch.py`

**Interfaces:**
- Produces: `fetch(out: Path, end: str) -> dict`（寫檔＋`manifest.json`）；`load_raw(raw: Path) -> dict[str, pd.DataFrame]`，key 為 `"^GSPC" "SPY" "QQQ" "SSO" "UPRO" "QLD" "TQQQ" "^VIX" "DTB3"`；股價表欄位 `date, close, adj`（字串日期 YYYY-MM-DD、float），DTB3 表欄位 `date, rate`（年利率 %，缺值 `.` 轉 NaN）。

- [ ] **Step 1：寫失敗測試** `test_load_raw_parses_finmind_and_fred(tmp_path)`：在 tmp_path 寫一個 `USStockPrice_SPY.json`（`{"status":200,"data":[{"date":"2020-01-02","Close":10,"Adj_Close":9,...}]}`）與 `FRED_DTB3.csv`（`observation_date,DTB3\n2020-01-02,1.5\n2020-01-03,.\n`），斷言 `load_raw(tmp_path)["SPY"]` 欄位為 `["date","close","adj"]`、`adj` 為 9.0；`["DTB3"]["rate"]` 第二列為 NaN。
- [ ] **Step 2：** `python -m pytest research_us/test_fetch.py -q` → FAIL（模組不存在）。
- [ ] **Step 3：實作。** 結構比照 `research_index/fetch.py`：FinMind URL `dataset=USStockPrice&data_id={id}&start_date=1990-01-01&end_date={end}`，每檔存 `USStockPrice_{id}.json`；FRED `https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3` 存 `FRED_DTB3.csv`；每檔記 url、sha256、rows、first、last；每次請求間隔 2 秒。`load_raw` 只讀檔、不連網，缺檔就跳過該 key。
- [ ] **Step 4：** 測試 PASS。
- [ ] **Step 5：實際下載** `python -m research_us.fetch --out $RAW --end 2026-12-09`，確認印出 9 個檔且 SPY 首日 1993-01-29、QQQ 1999-03-10、DTB3 首日 1954。
- [ ] **Step 6：commit**（只提交程式與測試）。

### Task 2：對齊日資料與資料檢查

**Files:**
- Create: `research_us/series.py`、`research_us/test_series.py`

**Interfaces:**
- Consumes: `load_raw`。
- Produces:
  - `INDEX = {"SPX": {"sig": "^GSPC", "etf": "SPY", "l2": "SSO", "l3": "UPRO"}, "NDX": {"sig": "QQQ", "etf": "QQQ", "l2": "QLD", "l3": "TQQQ"}}`
  - `build(raw: dict, key: str) -> pd.DataFrame`：以代表 ETF 的交易日為主軸，欄位 `date, sig_close, etf_close, etf_adj, l2_adj, l3_adj, rate`；槓桿 ETF 上市前 NaN；`rate` 前值補。
  - `qa(df: pd.DataFrame) -> dict`：`dup_dates`、`missing_sig`、`big_moves`（list of (date, 欄位, 日變動%)，|變動| ≥ 25%）、`div_yield_by_year`（`etf_adj` 報酬 − `etf_close` 報酬 的年合計 %）、`sig_uses_adj`（bool）。
  - 若 `sig_close` 有 |日變動| ≥ 40%，`build` 改用該檔 `adj` 當 `sig_close`，並在 `df.attrs["sig_uses_adj"] = True`。

- [ ] **Step 1：寫失敗測試**：
  - `test_build_forward_fills_rate`：DTB3 在某美股交易日缺值 → 該日 `rate` 等於前一日。
  - `test_build_leveraged_nan_before_listing`：l3 首日之前 `l3_adj` 為 NaN、之後有值。
  - `test_build_switches_signal_to_adj_on_split_jump`：`close` 某日從 100 掉到 50、`adj` 平滑 → `attrs["sig_uses_adj"]` 為 True 且 `sig_close` 等於 `adj`。
  - `test_qa_flags_big_move`：某日 +30% → 出現在 `big_moves`。
- [ ] **Step 2：** FAIL。
- [ ] **Step 3：實作** `build`、`qa`。SPX 的 `sig_close` 用 ^GSPC，日期以 SPY 交易日為準（^GSPC 1990–1993 的資料只拿來暖機：主軸從 ^GSPC 首日開始，`etf_*` 在 1993-01-29 前為 NaN）。
- [ ] **Step 4：** PASS。
- [ ] **Step 5：** 用實際資料跑 `qa`，印出結果，確認 SPY 年股息 1–3%、QQQ 0.5–1.5%，沒有重複日期。
- [ ] **Step 6：commit。**

### Task 3：各標的日報酬與模擬校正

**Files:**
- Create: `research_us/instruments.py`、`research_us/test_instruments.py`

**Interfaces:**
- Consumes: `build` 的輸出。
- Produces:
  - 常數 `WITHHOLD = 0.30`、`FEE_LEV = 0.0091`、`CASH_HAIRCUT = 0.5`、`SPREAD0 = 0.5`
  - `daily_returns(df, spread: float | dict = SPREAD0) -> pd.DataFrame`：欄位 `date, close (=sig_close), r_1x, r_2x, r_3x, r_cash, src_2x, src_3x`（`"actual"/"sim"`）；第一列（無前一日）丟掉；`etf_adj` 尚無資料的日子 `r_*` 為 NaN（交由研究程式以起始日截掉）。`spread` 可傳 `{2: x, 3: y}`。
  - `sim_error(df, spread) -> pd.DataFrame`：欄位 `標的, 年, 實際%, 模擬%, 差%`，只含重疊期。
  - `calibrate(df) -> dict[int, float]`：對 L=2、3 各自在利差 {0, 0.25, 0.5, 0.75, 1.0, 1.5} 中挑年度差方均根最小者；回傳 `{2: s2, 3: s3}`；另提供 `rmse(err: pd.DataFrame) -> dict[str, float]`。

- [ ] **Step 1：寫失敗測試**（數字全用手算）：
  - `test_withholding_on_dividend_day`：價格報酬 0、還原報酬 1% → `r_1x` ＝ 0.7%。
  - `test_sim_leveraged_formula`：r_1x含息 1%、rate 5%、spread 0.5 → `r_3x` ＝ 3×0.01 − 2×0.055/252 − 0.0091/252（槓桿模擬用**未扣**預扣稅的含息報酬）。
  - `test_splice_actual_after_listing`：上市第一天用模擬、第二天起用實際，`src_3x` 對應 `"sim"`、`"actual"`。
  - `test_cash_floor_zero`：rate 0.2% → `r_cash` ＝ 0。
- [ ] **Step 2：** FAIL。
- [ ] **Step 3：實作。** 實際報酬用 `pct_change(fill_method=None)` 並排除前一日為 NaN 的日子（同 `research_index.instruments._actual`）。
- [ ] **Step 4：** PASS。
- [ ] **Step 5：** 對 SPX、NDX 跑 `calibrate` 與 `rmse`，印出四檔的利差與方均根。任一 > 5 個百分點 → 停止並回報使用者。
- [ ] **Step 6：commit。**

### Task 4：通用回測引擎

**Files:**
- Create: `research_us/engine.py`、`research_us/test_engine.py`

**Interfaces:**
- Produces:
  - `COST = 0.0005`
  - `simulate(returns: pd.DataFrame, weights: pd.DataFrame, trade: np.ndarray, assets: tuple[str, ...], initial: dict[str, float] | None = None, cost: float = COST) -> pd.DataFrame`
    - `returns` 有 `date` 與每個資產的 `r_{a}`；`weights` 有每個資產的 `w_{a}`（含 `cash`，列加總 1）；`trade[t]` 為 T 日收盤的決定。
    - `initial` 預設全現金（`{"cash": 1.0}`）。
    - 回傳 `date, equity, turnover` 與每個資產的 `w_{a}`（當日收盤後實際權重）。
    - 成本：成交日對每個非現金資產 `abs(目標市值 − 現有市值) × cost` 從權益扣除，扣完再按目標權重分配（與 `research_index.engine.simulate` 同順序）。
  - 績效指標直接 import `research_index.engine.metrics`。

- [ ] **Step 1：寫失敗測試**：
  - `test_t_plus_1_timing`：比照 `research_index/test_engine.py::test_trade_timing_t_plus_1_close`，資產 `("1x","cash")`。
  - `test_cost_charged_on_trade`：一次 0→100% 的交易，權益乘上 (1 − 0.0005)。
  - `test_matches_taiwan_engine`：用 `research_index` 的 `rets()`、`tgt()` 同樣造法，隨機（固定 seed）產生 60 天的 r_50、r_l2、r_cash 與權重、trade；新引擎資產 `("50","l2","cash")`、`cost` 設 0，對照 `research_index.engine.simulate(..., costs=Costs(0,0,0))`（w_tx 全 0），權益差 < 1e-9。
- [ ] **Step 2：** FAIL。
- [ ] **Step 3：實作。**
- [ ] **Step 4：** PASS。
- [ ] **Step 5：commit。**

### Task 5：參數化訊號與曝險換算

**Files:**
- Create: `research_us/signals.py`、`research_us/test_signals.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Params`：`ema_b=60, band=0.02, vol_n=20, target=20.0, cap=1.5, thresh=0.2, ema_bull=200, dd=25.0, ema_conf=20, bottom_lever=2.0, use_i=True, use_bottom=True`；`TW = Params()`。
  - `exposure(close: np.ndarray, p: Params, detail: bool = False) -> np.ndarray | tuple[np.ndarray, np.ndarray]`：每日曝險 E；`detail=True` 時另回傳 `bottom_on`（bool 陣列，＝ 底部期間且 B 持有，對應 `index_strategy.compute` 的 `on & b`）。`use_i=False` → B 持有時 E＝1；`use_bottom=False` → 不加底部。演算法照 `index_strategy.compute`（B 的緩衝帶狀態機、I 的門檻與 regime 改變、底部的 armed／inpos 狀態機、`expo = where(on & b, max(e_i, bottom_lever), e_i)`），只把常數換成參數。
  - `to_weights(e: np.ndarray, max_lever: int) -> pd.DataFrame`：欄位 `w_1x, w_2x, w_3x, w_cash`。`max_lever=2`：E∈[1,2] → 1x＝2−E、2x＝E−1；E∈[0,1] → 1x＝E、其餘現金。`max_lever=3`：E∈[2,3] → 2x＝3−E、3x＝E−2，其餘同上。E 超過上限要 raise ValueError。
  - `trades(e: np.ndarray) -> np.ndarray`：`r_[False, abs(diff(e)) > 1e-12]`。
  - `ASSETS = ("1x", "2x", "3x", "cash")`。

- [ ] **Step 1：寫失敗測試**：
  - `test_tw_params_match_index_strategy_on_taiex`：讀 `tests/test_index_strategy.py` 用的造資料方法（或用固定 seed 產生 3,000 日的隨機漫步加上一段 −40% 的崩跌再回升），`exposure(c, TW)` 與 `index_strategy.compute(dates, c)["expo"]` 完全相等（`np.array_equal`）。
  - `test_tw_params_match_on_real_spx`：若環境變數 `US_RAW` 有設，就用真實 ^GSPC 收盤再比一次；沒設就 skip。
  - `test_to_weights_mapping`：E＝1.5、max_lever 2 → (0.5, 0.5, 0, 0)；E＝2.4、max_lever 3 → (0, 0.6, 0.4, 0)；E＝0 → 全現金；E＝2.5、max_lever 2 → ValueError。
  - `test_b_only_and_b_i`：`use_i=False, use_bottom=False` 的 E 只會是 0 或 1。
- [ ] **Step 2：** FAIL。
- [ ] **Step 3：實作。**
- [ ] **Step 4：** PASS；另外跑 `python -m pytest research_index tests/test_index_strategy.py -q` 確認既有測試全部仍通過。
- [ ] **Step 5：commit。**

### Task 6：第一輪報告（台股參數不動）

**Files:**
- Create: `research_us/evaluate.py`、`research_us/test_evaluate.py`、`research_us/study1.py`
- Create（產出）：`research_us/reports/us_r1_20261210.md`、`research_us/reports/us_r1_summary_20261210.md`

**Interfaces:**
- Consumes: Task 1–5 全部。
- Produces（`evaluate.py`，第二輪也用）：
  - `START = {"SPX": "1994-01-03", "NDX": "2000-01-03"}`
  - `prepare(raw: dict, key: str, spread: dict) -> pd.DataFrame`：`build`＋`daily_returns`，保留全部列（訊號要暖機）。
  - `run(rets: pd.DataFrame, p: Params, max_lever: int, start: str) -> pd.DataFrame`：在全部列算曝險，然後截到 `start` 起回測（初始部位 ＝ 當天的目標權重，不扣成本），回傳引擎曲線＋`expo` 欄。
  - `hold(rets, asset: str, start: str) -> pd.DataFrame`：長抱單一標的。
  - `half_half(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame`：日期取交集，每年第一個交易日再平衡回 50:50，回傳 `date, equity`。
  - `describe(curve) -> dict`：`research_index.engine.metrics` 加上分段年化（2000–02、2003–07、2008–09、2010–19、2020–21、2022、2023 起）、每年調整次數、`episodes`（底部加碼各段：`bottom_on` 連續為 True 的區間，列開始、結束、天數、組合報酬%；`run` 回傳中帶 `bottom_on` 欄）。
  - `PERIODS` 常數即上面七段。

- [ ] **Step 1：寫失敗測試**：
  - `test_half_half_uses_intersection_and_rebalances_yearly`：a 從 2019 開始、b 從 2020 開始 → 結果從 2020 第一日開始；兩邊各 +10%／0% 一整年後，次年初權重回 50:50。
  - `test_run_starts_at_start_with_target_weights`：`run` 回傳第一列日期 ＝ start、權益 1.0。
- [ ] **Step 2：** FAIL → **Step 3：** 實作 `evaluate.py` → **Step 4：** PASS。
- [ ] **Step 5：實作 `study1.py`**（`python -m research_us.study1 --raw $RAW --out-dir research_us/reports`）：
  - 開頭：資料檢查（Task 2 的 qa 結果，含訊號是否改用 Adj）、校正後的利差與模擬誤差表。
  - 三個範圍（SPX、NDX、各半）各一張表：長抱 1 倍、長抱 2 倍、長抱 3 倍、B、B＋I、B＋I＋底部（皆 `TW` 參數、max_lever 2），欄位：年化、最大回落、最長套牢天數、最差年、年化÷回落、每年調整次數、各分段年化。
  - 與台股並排：從 `research_index/reports/index_r6_summary_20261203.md` 第一節抄入台股數字（寫死在程式常數裡並註明出處）。
  - 底部加碼各段明細（SPX、NDX）。
  - 限制（設計 §11）。
  - 另寫 `us_r1_summary_20261210.md`：結論表＋3–5 點白話結論（由實作者看數字後寫，比照台股 summary 風格）。
- [ ] **Step 6：執行並檢查**：報告產生、所有數字非 NaN、長抱 SPY 1994 起年化落在 9–12% 之間（合理性檢查；不在範圍要查原因）。
- [ ] **Step 7：commit**（程式＋報告）。

### Task 7：第二輪報告（美股參數＋3 倍）

**Files:**
- Create: `research_us/study2.py`、`research_us/test_study2.py`
- Create（產出）：`research_us/reports/us_r2_20261210.md`、`research_us/reports/us_r2_summary_20261210.md`

**Interfaces:**
- Consumes: `evaluate.*`、`signals.Params`。
- Produces:
  - `walk_forward(curves: dict[str, pd.DataFrame], first_year: int, min_years: int = 5, score: str = "cagr") -> tuple[pd.DataFrame, pd.DataFrame]`：每年 Y 只用 Y 以前資料，`score="cagr"` 取年化最高、`"calmar"` 取年化÷|回落| 最高；某年沒有任何一組滿 `min_years` → 跳過該年。回傳（每年選中表：年、選中、當年%）與串接後曲線（`date, equity`）。
  - `stages(rets, start, max_lever=3) -> list[tuple[str, dict[str, pd.DataFrame], Params]]`：三階段：
    1. B：`ema_b × band`（20 組），I、底部用 TW 值。
    2. I：B 用第 1 階段**全期年化最高**的組，`target × cap`（9 組）。
    3. 底部：前兩階段選定，`dd × bottom_lever`（12 組）。
    每階段回傳（名稱、全部曲線、本階段選定的 Params）。
  - `neighbors(table: pd.DataFrame, best: dict, keys: list[str]) -> pd.DataFrame`：選中組合在每個參數軸上相鄰值的年化與回落。

- [ ] **Step 1：寫失敗測試**：
  - `test_walk_forward_picks_by_score`：兩條假曲線（A 年化高回落深、B 年化低回落淺）→ `score="cagr"` 選 A、`"calmar"` 選 B。
  - `test_walk_forward_skips_year_without_history`：所有曲線都不滿 5 年的年份不出現在結果中。
  - `test_neighbors_returns_adjacent_values`：參數軸 [40,60,100]、選中 60 → 結果含 40 與 100 兩列。
- [ ] **Step 2：** FAIL → **Step 3：** 實作 → **Step 4：** PASS。
- [ ] **Step 5：實作報告**（`python -m research_us.study2 --raw $RAW --out-dir research_us/reports`），SPX、NDX、各半各一節：
  - 參數範圍（事先固定，照 Global Constraints 抄）。
  - 每階段全部組合表（全期年化、回落、最差年；標註「全期會高估，僅參考」）。
  - 逐年滾動兩條（年化挑、年化÷回落挑），每個階段各自跑，`first_year` ＝ 起始年＋5；主要結論看第 3 階段。與第一輪 TW 參數、長抱 1 倍同期並排。限制中寫明：前兩階段的選定用了全期資料，第 3 階段的逐年滾動仍略為高估（和台股第四到六輪相同）。
  - 每年選中的參數表。
  - 選中參數 vs 台股參數對照，以及 `neighbors` 表；若選中組年化比任一相鄰值高出 3 個百分點以上而相鄰值都較差，標「不可靠」。
  - 3 倍的使用時間比例、底部加碼各段明細。
  - 各半：兩個指數各用自己逐年滾動的結果，按 `half_half` 合成。
  - summary 檔：結論表＋白話結論，明確回答「美股參數和台股差多少、差異是否有意義」，最後列出要和使用者討論的第三輪問題（3 倍湊法）。
- [ ] **Step 6：執行並檢查**：所有表無 NaN；逐年滾動每年都有選中值（第一年起）；執行時間記下來。
- [ ] **Step 7：** 跑全部測試 `python -m pytest research_us research_index tests/test_index_strategy.py -q` 全過。
- [ ] **Step 8：commit 並 push** 到 `claude/cool-hopper-ik39jb`。
