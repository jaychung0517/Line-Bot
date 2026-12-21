# 大盤策略頁（價位看板）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 研究台 App 加第三頁「大盤策略」：直立價位尺（觸發價距收盤／盤中的點數與 %）＋收合的 K 線、調整紀錄、回測績效。

**Architecture:** 純邏輯放 `training_app/board/`（呼叫 repo 根目錄的 `index_strategy` 與 `research_index`，不複製規則）；網路抓取與 Streamlit 分開；畫面是無建置步驟的自訂元件（照已核可示意圖改寫）。預設畫面只用加權指數資料，三個面板由元件送回「打開哪一個」，Python 才計算該面板資料。

**Tech Stack:** Python 3.12、Streamlit ≥1.46（`st.navigation`、`st.fragment(run_every=…)`、`components.declare_component`）、pandas／numpy、lightweight-charts 4.1.3（unpkg）、unittest（training_app CI）、pytest（根目錄 tests）。

**Spec:** `docs/superpowers/specs/2026-12-21-index-board-design.md`（示意圖原始碼：`docs/superpowers/specs/2026-12-21-index-board-mockup.html`，線上版 https://claude.ai/artifact/BFbiwEtDANdktTot1v4o64）

## Global Constraints

- 觸發價、配置、原因一律呼叫 `index_strategy`（`compute`、`triggers`、`alloc_text`、`reason_text`、`_since`），回測呼叫 `research_index`（`strategies6.combined_switch(f, kind="dd", x=25, bottom_lever=2.0)`、`engine.simulate`、`engine.metrics`、`instruments.daily_returns`、`series.adjusted_etf`）。
- 接近：|距收盤 %| ≤ 2；到不了：|距收盤 %| > 10。
- 時間一律台灣時間（`sim.rules.TPE`）；交易日用 `sim.rules.is_trading_day`／`next_trading_day` 與 `sim.prices.fetch_holidays`。
- 盤中顯示：交易日 09:00 ≤ 時間 < 13:30。當天收盤只在交易日 13:30 以後、證交所即時行情日期＝今天時才接上；13:30 前 FinMind 若已有今天那列也要丟掉。
- 回測：2016-01-04 起、100 萬、對照長抱 0050（含息）；調整紀錄與 K 線從 2016-01-01 起。
- 頁面：`st.Page("index_page.py", title="大盤策略", url_path="index")`；最寬 760px；淺色／深色都要能讀；元件不設大的最小高度。
- 不改 13:35 LINE 訊息的內容（`index_strategy.messages` 輸出不變）。
- 新套件 `__init__.py` 記 `LOADED_AT`，頁面開頭 `drop_stale("board", …)`。
- 文字用繁體中文；commit 訊息結尾加 session 的 Co-Authored-By／Claude-Session 兩行。

## Review Focus

1. 09:00～09:05 證交所即時行情還是昨天的日期 → 盤中列顯示「盤中資料暫時抓不到」，不能把昨天的數字當盤中（Task 2 `test_live_quote_with_old_date_is_fail`）。
2. 交易時段 FinMind 已經有今天那列（或即時行情有值）→ 不可當成收盤重算（Task 3 `test_drops_today_row_before_close`、`test_no_merge_before_1330`）。
3. 週末、連假打開 → 不顯示盤中，標題是下一個交易日；假日表抓不到只跳過週末（Task 2 `test_target_day_*`）。
4. 觸發價很多、彼此很近（例如 +0.5%、+1.0%、−0.8%、+15%、−12%）→ 尺上的標籤不重疊、超過 ±10% 放兩端（Task 5 Playwright 夾具 `many`）。
5. 回測或 K 線資料抓失敗 → 只有那個面板顯示錯誤文字，價位尺照常（Task 5 夾具 `error`、Task 6 頁面 try/except）。

---

### Task 1: `index_strategy` 補觸發價標籤與完整即時行情

**Files:**
- Modify: `index_strategy.py`
- Test: `tests/test_index_strategy.py`

**Interfaces:**
- Produces: `triggers(st) -> list[dict]`，每項多兩個鍵 `tag: str`、`dyn: bool`（原有 `price`、`dir`、`text` 不變）。
  | 情況 | tag | dyn |
  |---|---|---|
  | B 持有：跌破 EMA60−2% | `B 出場` | True |
  | B 出場：站回 EMA60+2%，買正2 | `買正2` | True |
  | B 出場：站回 EMA60+2%，買回 0050 | `B 買回` | True |
  | 底部期間：前高 | `回前高` | False |
  | 底部期間：這段低點 | `底部停損` | False |
  | 已跌滿 25%：EMA20 | `底部成立` | True |
  | 一年高點 −25% | `跌滿25%` | False |
  | EMA200（站上或跌破） | `EMA200` | True |
- Produces: `mis_quote() -> dict | None`：`{"date": "YYYY-MM-DD", "time": "HH:MM:SS", "close": float, "open": float|None, "high": float|None, "low": float|None, "prev": float|None}`（MIS 欄位 z、t、o、h、l、y、d；z 是 None／""／"-" 時回傳 None）。`mis_today()` 改成呼叫它並只回 `{"date", "close"}`，行為不變。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_triggers_have_tag_and_dyn():
    for seed in (1, 2, 3):
        d, c = series(seed=seed)
        st = ix.compute(d, c)
        for k in range(300, len(st), 37):
            for t in ix.triggers(st.iloc[: k + 1]):
                assert t["tag"] in {"B 出場", "買正2", "B 買回", "回前高", "底部停損", "底部成立", "跌滿25%", "EMA200"}
                assert t["dyn"] == (t["tag"] in {"B 出場", "買正2", "B 買回", "底部成立", "EMA200"})
            assert ix.triggers(st.iloc[: k + 1])[0]["tag"] in {"B 出場", "買正2", "B 買回"}

def test_mis_quote_parses_fields(monkeypatch):
    body = {"msgArray": [{"z": "39880.12", "t": "13:15:05", "o": "39500", "h": "39950", "l": "39400", "y": "39520.69", "d": "20261222"}]}
    monkeypatch.setattr(ix, "_get_json", lambda url, timeout=30, opener=None: body)
    q = ix.mis_quote()
    assert q == {"date": "2026-12-22", "time": "13:15:05", "close": 39880.12, "open": 39500.0, "high": 39950.0, "low": 39400.0, "prev": 39520.69}
    assert ix.mis_today() == {"date": "2026-12-22", "close": 39880.12}
```

`mis_quote` 測試要讓 MIS 首頁連線不出錯：在測試裡把 `urllib.request.build_opener` 換成回傳一個 `open()` 什麼都不做的物件，或讓 `mis_quote` 的首頁請求失敗時照舊只印訊息（現有寫法）。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python -m pytest -q tests/test_index_strategy.py`
Expected: 新的兩個 FAIL（`KeyError: 'tag'`、`AttributeError: mis_quote`），舊的 5 個 PASS。

- [ ] **Step 3: 實作** `triggers` 每個 `out.append` 加上表格的 `tag`、`dyn`；`mis_quote()` 從 `mis_today()` 抽出（同一個 cookie 開啟流程與重試 3 次）；`mis_today()` 改成 `q = mis_quote(); return {"date": q["date"], "close": q["close"]} if q else None`。

- [ ] **Step 4: 跑測試確認通過**

Run: `python -m pytest -q tests/test_index_strategy.py`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add index_strategy.py tests/test_index_strategy.py
git commit -m "大盤策略：觸發價加標籤與是否每天變動、即時行情完整欄位"
```

---

### Task 2: `board` 套件：價位尺與狀態的純邏輯

**Files:**
- Create: `training_app/board/__init__.py`（`LOADED_AT = time.time()`；把 repo 根目錄 `Path(__file__).resolve().parents[2]` 加進 `sys.path`，讓 `import index_strategy`、`research_index` 可用）
- Create: `training_app/board/logic.py`
- Test: `training_app/tests/test_board_logic.py`（unittest；開頭把 `training_app` 加進 `sys.path`，然後 `import board`）

**Interfaces:**
- Consumes: Task 1 的 `triggers`（含 `tag`、`dyn`）、`mis_quote` 的 dict 格式。
- Produces（`board.logic`）：
  - `NEAR_PCT = 2.0`、`FAR_PCT = 10.0`、`CLOSE_TIME = time(13, 30)`、`OPEN_TIME = time(9, 0)`、`SINCE = "2016-01-01"`
  - `tier(pct: float) -> str`：`"near"`（|pct| ≤ 2，容許 1e-9）、`"far"`（|pct| > 10）、否則 `"mid"`
  - `is_live(now: datetime, holidays: set[str]) -> bool`
  - `expected_close_day(now: datetime, holidays: set[str]) -> str`：交易日 13:30 以後＝今天，否則往前最近一個交易日
  - `target_day(last_close: str, holidays: set[str]) -> str`：`next_trading_day(last_close, holidays)`
  - `day_label(day: str) -> str`：`"12/22（一）"`
  - `alloc_short(x: float) -> str`：0→`現金`；1→`0050 100%`；1.23→`0050 77%＋正2 23%`
  - `levels(trig: list[dict], close: float, live: float | None) -> list[dict]`：每項 `{price, dir, text, tag, dyn, pts, pct, live_pct, tier}`，`pts = price − close`、`pct = (price/close − 1)×100`、`live_pct` 無盤中為 None；保持 `trig` 原順序
  - `state_line(st: pd.DataFrame) -> str`：例 `B 出場中（10/30 起）・底部加碼期間（B 買回時直接 100% 正2）`；底部三種：`加碼期間`、`等待確認`、`未成立`
  - `details(st: pd.DataFrame) -> list[list[str]]`：`[["底部", …], ["波動", …], ["均線", …]]`，文字同示意圖
  - `changes(st: pd.DataFrame, since: str = SINCE) -> list[dict]`：新的在前，`{d, frm, to, close, why}`（`frm`／`to` 為曝險，四捨五入 2 位；`why = ix.reason_text(st.iloc[: i + 1])`）
  - `board_args(st: pd.DataFrame, quote: dict | None, now: datetime, holidays: set[str], src: str) -> dict`：
    `{"asof", "prev", "close", "alloc", "state", "details", "title", "levels", "live", "live_state", "stale", "expected", "src"}`；
    `title = f"{day_label(target_day(asof))} 收盤的觸發價"`；`live_state`：非盤中 `"off"`、盤中但 quote 為 None 或日期≠今天 `"fail"`、否則 `"on"`；`live = {"time": "13:15", "value", "pts", "pct"}`（`live_state != "on"` 時為 None，`levels` 的 `live_pct` 也全為 None）；`expected = expected_close_day(now, holidays)`、`stale = asof < expected`；`alloc = ix.alloc_text(st.iloc[-1])`

- [ ] **Step 1: 寫失敗的測試**（合成序列沿用 `tests/test_index_strategy.py` 的 `series()` 做法，`now` 用 `datetime(…, tzinfo=TPE)`，假日用空集合，另外一組含 `"2026-12-25"`）

```python
class LevelTests(unittest.TestCase):
    def test_tier_boundaries(self):
        self.assertEqual([logic.tier(v) for v in (2.0, -2.0, 2.01, 10.0, -10.0, 10.01, -10.5)],
                         ["near", "near", "mid", "mid", "mid", "far", "far"])
    def test_levels_distance(self):
        L = logic.levels([{"price": 42493.0, "dir": ">=", "text": "買 100% 正2（底部加碼）", "tag": "買正2", "dyn": True}], 39520.69, 39880.0)
        self.assertAlmostEqual(L[0]["pts"], 2972.31, places=2)
        self.assertAlmostEqual(L[0]["pct"], 7.5216, places=3)
        self.assertAlmostEqual(L[0]["live_pct"], 6.5521, places=3)
        self.assertEqual(L[0]["tier"], "mid")
    def test_board_args_matches_line_message(self):
        st = ix.compute(*series())
        a = logic.board_args(st, None, datetime(2026, 12, 21, 20, 0, tzinfo=TPE), set(), "FinMind")
        self.assertEqual([x["price"] for x in a["levels"]], [t["price"] for t in ix.triggers(st)])
        self.assertEqual(a["alloc"], ix.alloc_text(st.iloc[-1]))
        status, _ = ix.messages(st, "FinMind")
        self.assertIn(a["alloc"], status)

class SessionTests(unittest.TestCase):
    def test_target_day_after_friday_close_is_monday(self): self.assertEqual(logic.target_day("2026-12-18", set()), "2026-12-21")
    def test_target_day_skips_holiday(self): self.assertEqual(logic.target_day("2026-12-24", {"2026-12-25"}), "2026-12-28")
    def test_live_window(self):
        self.assertEqual([logic.is_live(datetime(2026, 12, 21, h, m, tzinfo=TPE), set()) for h, m in ((8, 59), (9, 0), (13, 29), (13, 30))], [False, True, True, False])
        self.assertFalse(logic.is_live(datetime(2026, 12, 19, 10, 0, tzinfo=TPE), set()))   # 週六
    def test_expected_close_day(self):
        self.assertEqual(logic.expected_close_day(datetime(2026, 12, 21, 13, 29, tzinfo=TPE), set()), "2026-12-18")
        self.assertEqual(logic.expected_close_day(datetime(2026, 12, 21, 13, 30, tzinfo=TPE), set()), "2026-12-21")
    def test_live_quote_with_old_date_is_fail(self):
        st = ix.compute(*series())   # 最後一天要設成 2026-12-18（週五），讓 12/21 10:00 是盤中
        q = {"date": "2026-12-18", "time": "13:30:00", "close": 1.0, "open": None, "high": None, "low": None, "prev": None}
        a = logic.board_args(st, q, datetime(2026, 12, 21, 9, 2, tzinfo=TPE), set(), "FinMind")
        self.assertEqual(a["live_state"], "fail"); self.assertIsNone(a["live"])
        self.assertTrue(all(x["live_pct"] is None for x in a["levels"]))
    def test_stale_when_today_close_missing(self):   # 同上序列（到 12/18）、now=12/21 15:00 → stale True、title 是 12/21（一）
        ...
    def test_title_on_saturday_is_monday(self): ...   # now=12/19 週六，title 以「12/21（一）」開頭，live_state "off"

class ChangeTests(unittest.TestCase):
    def test_changes_newest_first_and_since(self):
        st = ix.compute(*series())
        C = logic.changes(st, since="2016-06-01")
        self.assertTrue(all(c["d"] >= "2016-06-01" for c in C))
        self.assertEqual([c["d"] for c in C], sorted((c["d"] for c in C), reverse=True))
        self.assertTrue(all(abs(c["to"] - c["frm"]) > 1e-9 for c in C))
    def test_alloc_short(self):
        self.assertEqual([logic.alloc_short(x) for x in (0, 1, 1.23, 2)], ["現金", "0050 100%", "0050 77%＋正2 23%", "0050 0%＋正2 100%"])
```

`series()` 在這個測試檔自己寫一份，日期改成以 2026-12-18 結尾的連續工作日（`pd.bdate_range(end="2026-12-18", periods=900)`），讓時間相關測試對得上。省略號的兩個測試照註解寫出斷言。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python -m unittest training_app/tests/test_board_logic.py -v`
Expected: FAIL（`ModuleNotFoundError: board`）

- [ ] **Step 3: 實作 `board/__init__.py` 與 `board/logic.py`**（照 Interfaces；`state_line`、`details` 的文字照示意圖 `status()` 與 spec 第 3 節「一行狀態」）

- [ ] **Step 4: 跑測試確認通過**

Run: `python -m unittest training_app/tests/test_board_logic.py -v`
Expected: 全部 OK

- [ ] **Step 5: Commit**

```bash
git add training_app/board/__init__.py training_app/board/logic.py training_app/tests/test_board_logic.py
git commit -m "大盤策略頁：價位、距離、盤中狀態與調整紀錄的純邏輯"
```

---

### Task 3: `board.data`：加權指數歷史（含開高低）與當天收盤的接法

**Files:**
- Create: `training_app/board/data.py`
- Test: `training_app/tests/test_board_data.py`

**Interfaces:**
- Consumes: `index_strategy.FINMIND`（同一個 FinMind 網址）、`index_strategy.mis_quote`、`sim.rules.is_trading_day`、`board.logic.CLOSE_TIME`
- Produces:
  - `fetch_index_history(end: str, token: str = "", getter=None) -> tuple[pd.DataFrame, str]`：欄位 `date, open, high, low, close`（1999-01-01 起、`close > 0`、依日期排序、去重）；FinMind（`max`→`high`、`min`→`low`，有 token 時帶 `Authorization: Bearer`）失敗或空 → Yahoo `^TWII`；都失敗 `raise RuntimeError("加權指數歷史資料取得失敗（FinMind、Yahoo 都失敗）")`。`getter(url, headers) -> dict` 給測試注入。
  - `merge_today(hist: pd.DataFrame, quote: dict | None, now: datetime, holidays: set[str]) -> tuple[pd.DataFrame, bool]`：先丟掉 `date ≥ 今天` 且「今天還沒 13:30 或非交易日」的列；只有交易日、`now ≥ 13:30`、`quote["date"] == 今天` 才用 quote 取代／接上今天那列（開高低缺就用 close）。回傳（新表, 有沒有接上）。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_drops_today_row_before_close(self):
    h = frame(["2026-12-18", "2026-12-21"])          # FinMind 已經有今天那列
    df, used = data.merge_today(h, None, datetime(2026, 12, 21, 11, 0, tzinfo=TPE), set())
    self.assertEqual(df["date"].iloc[-1], "2026-12-18"); self.assertFalse(used)
def test_no_merge_before_1330(self):
    df, used = data.merge_today(frame(["2026-12-18"]), quote("2026-12-21", 39880.0), datetime(2026, 12, 21, 13, 29, tzinfo=TPE), set())
    self.assertFalse(used); self.assertEqual(len(df), 1)
def test_merge_after_close_replaces_today(self):
    df, used = data.merge_today(frame(["2026-12-18", "2026-12-21"]), quote("2026-12-21", 39521.0), datetime(2026, 12, 21, 13, 31, tzinfo=TPE), set())
    self.assertTrue(used); self.assertEqual((df["date"].iloc[-1], df["close"].iloc[-1]), ("2026-12-21", 39521.0)); self.assertEqual(len(df), 2)
def test_quote_with_other_date_ignored(self): ...   # 13:40 但 quote 日期是 12/18 → used False
def test_holiday_never_merges(self): ...            # 12/25 在 holidays，13:40 有 12/25 的 quote → used False
def test_fetch_finmind_then_yahoo(self):            # getter 回傳 FinMind 格式 → 欄位與排序；getter 丟例外且 Yahoo 被換成假函式 → 用 Yahoo
    ...
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `python -m unittest training_app/tests/test_board_data.py -v`
Expected: FAIL（`cannot import name 'data'`）

- [ ] **Step 3: 實作 `board/data.py`**（Yahoo 用 `yfinance.download("^TWII", start="1999-01-01", progress=False, auto_adjust=False)`，只在 FinMind 失敗時才 import；Yahoo 函式做成模組層級 `_yahoo()` 方便測試替換）

- [ ] **Step 4: 跑測試確認通過**

Run: `python -m unittest training_app/tests/test_board_data.py -v`
Expected: 全部 OK

- [ ] **Step 5: Commit**

```bash
git add training_app/board/data.py training_app/tests/test_board_data.py
git commit -m "大盤策略頁：加權指數歷史與收盤後接上當天收盤"
```

---

### Task 4: `board.backtest`：2016 起回測與 K 線面板資料

**Files:**
- Create: `training_app/board/backtest.py`
- Test: `training_app/tests/test_board_backtest.py`

**Interfaces:**
- Consumes: `research_index.series.adjusted_etf`、`research_index.instruments.daily_returns`、`research_index.strategies6.combined_switch`、`research_index.engine.simulate`、`engine.metrics`、`engine.Costs`；`board.logic.changes`、`SINCE`
- Produces:
  - `START = "2016-01-04"`
  - `fetch_inputs(end: str, token: str = "", getter=None) -> dict[str, pd.DataFrame]`：鍵 `taiex`（TaiwanStockPrice TAIEX，1999-01-01）、`tr`（TaiwanStockTotalReturnIndex TAIEX，2003-01-01）、`p50`（TaiwanStockPrice 0050，2003-06-01）、`div50`（TaiwanStockDividendResult 0050，2003-06-01）、`pl2`（TaiwanStockPrice 00631L，2014-10-01）；任一失敗 `raise RuntimeError("回測資料取得失敗：<dataset> <id>")`
  - `build_series(raw: dict[str, pd.DataFrame]) -> pd.DataFrame`：欄位 `date, taiex_close, tr, etf50_adj, l2_adj, tx_cont`（`tx_cont` 全 NaN）；做法同 `research_index.series.build`（TAIEX 去零值去重、`tr` 由 `price` 改名、0050 用配息還原、00631L `lever=2`）
  - `run(series: pd.DataFrame, start: str = START) -> dict`：`{"end", "d", "s", "b", "yr", "m"}`；`s`／`b` 是權益（萬，起點 100）；`yr = {"2016": [s%, b%], …}`（一位小數）；`m = {"s": {cagr, max_dd, worst_year, worst_year_label}, "b": {…}}`；起始部位＝`start` 前一個交易日的策略目標配置；0050 對照從 `{"w_50": 1.0}` 開始、不交易
  - `kline_payload(hist: pd.DataFrame, st: pd.DataFrame, since: str = SINCE) -> dict`：`{"d","o","h","l","c","e20","e60","e200","x","chg"}`（`x` 為曝險；`chg = [{"d","frm","to"}…]` 取自 `logic.changes`；數值四捨五入到整數，`x` 兩位）

- [ ] **Step 1: 寫失敗的測試**（合成 raw：用 `tests/test_index_strategy.py` 的隨機序列當 TAIEX，`tr` ＝ TAIEX×1.0001^i，0050 ＝ TAIEX/1000、無配息，00631L 從 2014-10 起 ＝ 兩倍日報酬累乘）

```python
def test_weights_follow_combined_switch(self):
    s = backtest.build_series(raw)
    full = daily_returns(s); tgt, _ = combined_switch(full[["date", "taiex_close"]], kind="dd", x=25, bottom_lever=2.0)
    out = backtest.run(s, start=START_IN_SERIES)
    self.assertEqual(out["d"][0], START_IN_SERIES); self.assertAlmostEqual(out["s"][0], 100.0, delta=0.5)
    self.assertEqual(sorted(out["yr"]), sorted({d[:4] for d in out["d"]}))
    self.assertEqual(set(out["m"]["s"]), {"cagr", "max_dd", "worst_year", "worst_year_label"})
def test_buy_hold_matches_0050_return(self):   # b 的最後值 ≈ 100 × 0050 還原價（尾/頭），誤差 < 0.5%
    ...
def test_kline_payload_lengths_and_since(self):
    p = backtest.kline_payload(hist, ix.compute(hist["date"], hist["close"]), since=SINCE_IN_SERIES)
    self.assertTrue(all(len(p[k]) == len(p["d"]) for k in "ohlc"))
    self.assertGreaterEqual(p["d"][0], SINCE_IN_SERIES)
    self.assertTrue(all(c["d"] >= SINCE_IN_SERIES for c in p["chg"]))
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `python -m unittest training_app/tests/test_board_backtest.py -v`
Expected: FAIL（`cannot import name 'backtest'`）

- [ ] **Step 3: 實作 `board/backtest.py`**

- [ ] **Step 4: 跑測試確認通過**

Run: `python -m unittest training_app/tests/test_board_backtest.py -v`
Expected: 全部 OK

- [ ] **Step 5: 用真資料核對一次**（不進 CI）：`fetch_inputs("2026-12-21")` → `run` 的 `m.s.cagr` ≈ 27.9、`max_dd` ≈ −28.7、0050 `cagr` ≈ 22.6（spec 第 3 節，12/21 資料）。數字不同要先找原因再往下。

- [ ] **Step 6: Commit**

```bash
git add training_app/board/backtest.py training_app/tests/test_board_backtest.py
git commit -m "大盤策略頁：2016 起回測與 K 線面板資料"
```

---

### Task 5: 畫面元件

**Files:**
- Create: `training_app/board/component/index.html`（由 `docs/superpowers/specs/2026-12-21-index-board-mockup.html` 改寫）
- Create: `training_app/board/ui.py`
- Create（驗證用、不進 CI）：`training_app/board/component/dev.html`＋`training_app/board/component/fixtures.json`

**Interfaces:**
- Consumes: Task 2 `board_args` 的 dict、Task 4 `kline_payload`／`run` 的 dict、Task 2 `changes` 的 list
- Produces:
  - `board.ui.index_board(args: dict, key: str = "index_board") -> dict | None`（`components.declare_component("index_board", path=…/component)`，`default=None`）
  - 元件收到的 `args`：`{"main": board_args, "pane": "k"|"c"|"p"|None, "data": dict|list|{"error": str}|None, "ack": int}`
  - 元件送回：`{"type": "pane", "pane": "k"|"c"|"p"|None, "seq": int}`（點同一顆收起來＝`None`）、`{"type": "refresh", "seq": int}`

改寫重點（其餘照示意圖）：
- 資料改從 `streamlit:render` 的 `args` 來（拿掉 `fetch('data.json')` 與內嵌 `__D0__`）；收到 `componentReady` 協定同 `training_app/sim/component/index.html` 第 269–285、582–602 行（`post`、`setFrameHeight`、`theme.base` → `data-theme`）。
- 高度：`ResizeObserver` 量 `.frame` 實際高度送 `setFrameHeight`，不設最小高度。
- 尺上標籤用 `main.levels[].tag`、`dyn`、`tier`；`live_state` 為 `"fail"` 時盤中列顯示「盤中資料暫時抓不到」、尺上不畫盤中線；`"off"` 不顯示盤中列；`stale` 為 true 時標題上方加一行「還沒拿到 {expected} 收盤，以下是 {asof} 收盤的資料」（日期用 M/D）。
- 盤中列旁放「更新」按鈕（只在 `live_state` 不是 `"off"` 時出現），送 `{"type": "refresh", "seq"}`。
- 面板：按鈕只送事件、顯示「讀取資料中…」；`pane` 與 `data` 對得上才畫；`data.error` 顯示錯誤文字。K 線價位虛線的標題用 `tag`＋距收盤 %。
- 拿掉示意圖的「示意圖」標籤與示意數字說明。

- [ ] **Step 1: 寫 `fixtures.json`**：`normal`（12/21 的 main＋三個面板資料，可由 Task 2/4 函式產生後存檔）、`many`（levels：+0.5%、+1.0%、−0.8%、+15%、−12%，`live_state: "on"`）、`fail`（`live_state: "fail"`、`stale: true`）、`error`（`pane: "p"`、`data: {"error": "回測資料取得失敗：TaiwanStockPrice 0050"}`）。`dev.html` 用 iframe 載入 `index.html`，依網址 `#夾具名` 送 `streamlit:render`，並把元件送回的事件印到頁面上。

- [ ] **Step 2: 實作 `index.html` 與 `ui.py`**

- [ ] **Step 3: Playwright 檢查**（`python -m http.server` 在 `training_app/board/component` 開，腳本放 scratchpad）：390×844、820×1180、1180×820、1300×900 × 淺色／深色，四個夾具各截圖；斷言 `pageerror` 與 console error 為 0、`document.documentElement.scrollWidth <= 視窗寬`；`normal` 在 390×844 時最後一個價位標籤的下緣 < 844；`many` 的 `.lb` 兩兩不重疊（`getBoundingClientRect`）；點三顆按鈕各送出一次正確的 `pane` 事件，再點一次送出 `null`；`fail` 夾具點「更新」送出 `refresh`。看截圖確認與示意圖第二版一致。

- [ ] **Step 4: Commit**

```bash
git add training_app/board/component training_app/board/ui.py
git commit -m "大盤策略頁：畫面元件（直立價位尺與三個收合面板）"
```

---

### Task 6: 頁面組裝、選單與文件

**Files:**
- Create: `training_app/index_page.py`
- Modify: `training_app/app.py`（`st.navigation` 加第三頁）
- Modify: `README.md`（「大盤策略 B＋I＋底部通知」那節後加「大盤策略頁（2026-12-21 起）」三五行：網址 `/index`、內容、與 LINE 同一套計算）
- Modify: `training_app/README.md`（第一段「App 有兩頁」改三頁）
- Modify: `docs/superpowers/specs/2026-12-21-index-board-design.md`（狀態改「已核可，實作中」）

**Interfaces:**
- Consumes: Task 2–5 全部
- 頁面流程：
  1. `drop_stale("board", Path(__file__).with_name("board"))`、`drop_stale("sim", …)`（借用 `sim.rules`／`sim.prices`）。
  2. 快取：`_holidays(year)` `@st.cache_data(ttl=24*3600)` → `sim.prices.fetch_holidays`（今年＋明年合併）；`_history(end)` `ttl=600` → `fetch_index_history(end, token)`；`_quote()` `ttl=30` → `ix.mis_quote()`；`_backtest(end)` `ttl=12*3600` → `run(build_series(fetch_inputs(end, token)))`。失敗拋例外不快取。
  3. 事件：讀 `st.session_state.get("index_board")`，`seq` 大於 `st.session_state.board_ack` 才處理：`pane` → 設 `st.session_state.board_pane`；`refresh` → `_quote.clear()`、`_history.clear()`。處理完 `board_ack = seq`，傳給元件的 `ack`。
  4. `hist, used = merge_today(_history(today), _quote() if 13:30 後 else None, now, holidays)` → `st_df = ix.compute(hist["date"], hist["close"])` → `main = board_args(st_df, _quote() if is_live else None, now, holidays, src)`。
  5. 面板資料只算打開的那個：`k` → `kline_payload(hist, st_df)`；`c` → `changes(st_df)`；`p` → `_backtest(today)`；例外 → `{"error": str(e)}`。
  6. 整段包在 `st.fragment(run_every="60s" if is_live(now, holidays) else None)` 裡；`_history` 失敗 → `st.error("加權指數資料取不到：…")`，不畫元件。
- [ ] **Step 1: 寫頁面與選單**（`app.py`：`st.Page("index_page.py", title="大盤策略", url_path="index")` 放在「模擬下單」後面）

- [ ] **Step 2: 全部測試**

Run: `python -m unittest discover -s training_app/tests -p 'test_*.py' -v && python -m compileall -q training_app && python -m pytest -q tests/test_index_strategy.py`
Expected: 全部 OK／passed（含既有型態訓練、模擬下單測試）

- [ ] **Step 3: 本機實際開一次**：`pip install -r training_app/requirements.txt`，`streamlit run training_app/app.py --server.headless true`，Playwright 開 `http://localhost:8501/index`（390×844）截圖：價位尺出現、三個面板逐一打開有內容；再開 `/` 與 `/sim` 確認另外兩頁照常（沒有密鑰時是示範模式）。核對頁面配置與觸發價和 `ix.messages` 當天輸出相同。

- [ ] **Step 4: 文件與 Commit**

```bash
git add training_app/index_page.py training_app/app.py README.md training_app/README.md docs/superpowers/specs/2026-12-21-index-board-design.md
git commit -m "大盤策略頁：研究台第三頁，網址 /index"
```

- [ ] **Step 5: 推到分支** `git push -u origin claude/serene-fermi-dqasy1`
