# 模擬下單頁 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在現有私人 Streamlit App 加一個「模擬下單」頁：看 13:35 推送個股的 K 線、按買入／賣出，價格與報酬率寫入雲端硬碟試算表。

**Architecture:** `training_app/app.py` 改成 `st.navigation` 目錄，訓練程式原封搬到 `train_page.py`。新頁 `sim_page.py` 只做組裝；邏輯在 `training_app/sim/` 套件（純規則、推送名單、試算表、股價、動作），畫面是一個無建置的 Streamlit 自訂元件（`sim/component/index.html`，改寫自已核可的示意圖）。15:40 影子掃描加一步呼叫 `sim.fill_job` 補價格。

**Tech Stack:** Python 3.12、Streamlit ≥1.46（`st.navigation(position="top")`）、google-api-python-client（Drive v3＋Sheets v4，`drive.file` 範圍）、FinMind 公開 API（urllib）、lightweight-charts 4.1.3（unpkg）、unittest、Playwright（只做本機截圖驗證）。

**Spec:** `docs/superpowers/specs/2026-12-12-sim-trading-design.md`；示意圖原始碼 `/tmp/claude-0/s/431467262060/scratchpad/mock/index.html`（若已被清掉，從 https://claude.ai/artifact/CTjWfVcRLn5bEasWu1t4Cw 讀回）。

## Global Constraints

- 不改正式選股程式、LINE 推播、`snapshots/`、`laoyu_signals/`、型態訓練的行為與 Supabase。
- 型態訓練程式碼搬檔時內容不改，只拿掉 `st.set_page_config(...)` 那一句。
- 所有日期判斷用台灣時間 `ZoneInfo("Asia/Taipei")`；伺服器時區是 UTC。
- 試算表欄位順序固定：`日期, 代碼, 名稱, 型態／理由, 備註, 買入價, 賣出日期, 賣出價, 報酬率`。
- 測試表名稱「模擬下單_測試」、正式表「我的觀察清單」，都在 `TW_VOLUME_GDRIVE_FOLDER_ID`／`V2_影子掃描`。
- 密鑰名稱：`TW_VOLUME_GDRIVE_CLIENT_ID`、`TW_VOLUME_GDRIVE_CLIENT_SECRET`、`TW_VOLUME_GDRIVE_REFRESH_TOKEN`、`TW_VOLUME_GDRIVE_FOLDER_ID`、`SIM_SHEET_MODE`（`test`／`live`，預設 `test`）、選用 `FINMIND_TOKEN`。
- `sim/` 裡除了 `ui.py`，都不能 import streamlit（`fill_job` 在 GitHub Actions 執行，那裡沒裝 Streamlit）。
- `sim/` 套件用同目錄匯入：Streamlit 會把 `training_app/` 放進 `sys.path`，所以寫 `from sim.rules import ...`；測試開頭 `sys.path.insert(0, str(Path(__file__).resolve().parents[1]))`。
- 測試指令：`python -m unittest discover -s training_app/tests -p 'test_*.py'`（CI `training_gallery_checks.yml` 也跑這個）。
- Commit 訊息不寫模型名稱；結尾加 session 規定的兩行署名。

## Review Focus

1. **使用者手動改了試算表**（刪一列、插一列、代碼被試算表轉成數字、空白列）→ 頁面照常顯示能解析的列，寫入時依「日期＋代碼」重新找列號，不能改到別人那列。測試在 Task 4、5。
2. **Streamlit 重新執行時元件回傳同一個動作**（每次 rerun 都會拿到上一次的值）→ 同一個動作只能執行一次。測試在 Task 5（`should_handle`）。
3. **伺服器在 UTC**：台灣週六凌晨 01:00 在 UTC 還是週五 → 賣出要用週五收盤、09:00 取消期限照台灣時間。測試在 Task 2。
4. **外部服務失敗**（Sheets 權限錯誤、FinMind 限流或沒資料、證交所假日表抓不到）→ 頁面顯示錯誤訊息、不當機、不顯示「已寫入」。測試在 Task 5、6。
5. **查不到資料的股號**（打錯、下市、剛上市沒 K 棒）→ 不能買入，顯示訊息。測試在 Task 5。

---

### Task 1: 拆出目錄頁（型態訓練不變）

**Files:**
- Create: `training_app/train_page.py`（內容＝原 `app.py` 去掉 `st.set_page_config(...)` 兩行）
- Modify: `training_app/app.py`（整檔改成目錄）
- Create: `training_app/sim_page.py`（暫時只放一行標題，Task 7 再填）
- Modify: `training_app/tests/test_fragment_pool.py:84`、`training_app/tests/test_stage1_release.py:24`（`"app.py"` → `"train_page.py"`）
- Modify: `training_app/requirements.txt`（`streamlit>=1.46,<2`）

**Interfaces:**
- Produces: 頁面路徑 `/`（型態訓練，default）與 `/sim`（模擬下單）。

- [ ] **Step 1:** `git mv training_app/app.py training_app/train_page.py`，刪掉 `st.set_page_config(page_title="K 線決策訓練", ...)` 那兩行。
- [ ] **Step 2:** 新 `training_app/app.py`：`st.set_page_config(page_title="Line-Bot 研究台", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")`；`st.navigation([st.Page("train_page.py", title="型態訓練", default=True), st.Page("sim_page.py", title="模擬下單", url_path="sim")], position="top").run()`。
- [ ] **Step 3:** 改兩個測試讀 `train_page.py`，執行全部測試。
  Run: `python -m unittest discover -s training_app/tests -p 'test_*.py'` → Expected: 全部 OK（數量與改之前相同）。
- [ ] **Step 4:** 驗證搬檔只差那一句：`git diff -M HEAD --stat` 顯示 rename；`git diff -M HEAD -- training_app/train_page.py` 只有刪除 set_page_config 兩行。
- [ ] **Step 5:** 本機 `pip install "streamlit>=1.46,<2"`，確認 `inspect.signature(st.navigation)` 有 `position`；`streamlit run training_app/app.py --server.headless true` 開 `/` 與 `/sim` 都沒有例外（訓練頁沒有 Supabase 時顯示的訊息跟改之前一樣）。
- [ ] **Step 6:** Commit「型態訓練搬到 train_page.py，app.py 改為兩頁目錄」。

### Task 2: 交易規則（純函式）

**Files:**
- Create: `training_app/sim/__init__.py`（空）、`training_app/sim/rules.py`
- Test: `training_app/tests/test_sim_rules.py`

**Interfaces:**
- Produces（`sim.rules`）：
  - `TPE = ZoneInfo("Asia/Taipei")`
  - `@dataclass Trade: click: str; code: str; name: str = ""; tag: str = ""; note: str = ""; buy_price: float | None = None; sell_date: str | None = None; sell_price: float | None = None; ret: float | None = None; row: int | None = None`，`key` 屬性 `(click, code)`。日期一律 `YYYY-MM-DD`；`buy_price is None`＝待開盤；`sell_date` 有值且 `sell_price is None`＝待收盤；`row` 是試算表列號（1 起算、表頭是 1）。
  - Bars：`dict`，鍵 `d o h l c v`，各為等長 list，`d` 為 `YYYY-MM-DD` 升冪。
  - `is_trading_day(day, holidays: set[str]) -> bool`、`next_trading_day(day, holidays) -> str`
  - `sell_target_date(now: datetime, holidays) -> str`：台灣日期是交易日就用當天，否則往前找最近交易日（不看幾點，甲案）。
  - `fill_buy(click, bars) -> tuple[str, float] | None`：第一根 `d > click` 的（日期, 開盤）。
  - `fill_sell(sell_date, bars) -> float | None`：`d == sell_date` 的收盤；沒有那根但已有更晚的 K 棒（臨時休市）→ 用 `sell_date` 之前最近一根的收盤；都沒有 → None。
  - `status(t, now, holidays) -> str`：`"closed"`（有賣出價）、`"pending_close"`（有賣出日沒賣出價）、`"open"`（有買入價）、`"pending_open"`（台灣時間早於 `next_trading_day(click)` 09:00）、`"filled_wait"`（其餘）。
  - `can_cancel(t, now, holidays) -> bool`（＝`status == "pending_open"`）
  - `ret_pct(buy, sell) -> float`（四捨五入到 2 位）、`holding_days(bars, start, end) -> int`（含頭尾的 K 棒數）
  - `combine_tags(tags: list[str]) -> str`（`"＋".join`，空 → `"自選"`）、`append_note(old, new) -> str`（用 `"；"` 接，任一邊空就不加分隔）
  - `is_held(trades, code) -> bool`（有任何一筆 `sell_date is None`）

- [ ] **Step 1: 寫測試**（`bars` 用 12/09、12/10、12/11 三根的小樣本）

```python
def test_next_trading_day_skips_weekend_and_holiday(self):
    self.assertEqual(next_trading_day("2026-12-11", set()), "2026-12-14")
    self.assertEqual(next_trading_day("2026-12-11", {"2026-12-14"}), "2026-12-15")

def test_backfill_buy_uses_day_after_click_not_signal(self):   # 12/10 補買 12/8 的訊號
    self.assertEqual(fill_buy("2026-12-10", BARS), ("2026-12-11", 121.0))
    self.assertIsNone(fill_buy("2026-12-11", BARS))             # 待開盤

def test_sell_target_date_taipei(self):
    utc = timezone.utc
    self.assertEqual(sell_target_date(datetime(2026,12,11,12,0,tzinfo=utc), set()), "2026-12-11")  # 週五晚上 20:00
    self.assertEqual(sell_target_date(datetime(2026,12,11,17,0,tzinfo=utc), set()), "2026-12-11")  # 台灣週六 01:00
    self.assertEqual(sell_target_date(datetime(2026,12,11,3,0,tzinfo=utc), set()), "2026-12-11")   # 盤中 11:00

def test_fill_sell_missing_bar(self):
    self.assertEqual(fill_sell("2026-12-11", BARS), 129.5)
    self.assertIsNone(fill_sell("2026-12-14", BARS))              # 待收盤
    self.assertEqual(fill_sell("2026-12-10", BARS_WITHOUT_1210), 125.0)  # 臨時休市：用前一根

def test_status_and_cancel_window(self):
    t = Trade(click="2026-12-11", code="1519")
    self.assertEqual(status(t, tpe(2026,12,14,8,59), set()), "pending_open")
    self.assertTrue(can_cancel(t, tpe(2026,12,14,8,59), set()))
    self.assertEqual(status(t, tpe(2026,12,14,9,0), set()), "filled_wait")
    self.assertFalse(can_cancel(t, tpe(2026,12,14,9,0), set()))

def test_small_helpers(self):
    self.assertEqual(ret_pct(121.0, 129.5), 7.02)
    self.assertEqual(combine_tags([]), "自選")
    self.assertEqual(combine_tags(["低檔FVG回踩", "老余 ICT破底翻"]), "低檔FVG回踩＋老余 ICT破底翻")
    self.assertEqual(append_note("a", "b"), "a；b"); self.assertEqual(append_note("", "b"), "b")
    self.assertEqual(holding_days(BARS, "2026-12-10", "2026-12-11"), 2)
```

- [ ] **Step 2:** 執行，確認失敗（`ModuleNotFoundError: sim`）。
- [ ] **Step 3:** 實作 `sim/rules.py`。
- [ ] **Step 4:** `python -m unittest training_app/tests/test_sim_rules.py`（在 repo 根目錄）→ OK。
- [ ] **Step 5:** Commit「模擬下單：交易規則」。

### Task 3: 推送名單

**Files:**
- Create: `training_app/sim/signals.py`
- Test: `training_app/tests/test_sim_signals.py`（在暫存資料夾自己寫小的 `snapshots/` 與 `laoyu_signals/` 樣本）

**Interfaces:**
- Produces（`sim.signals`）：
  - `GROUPS`：依序 `("main","low_surge","低檔爆量轉強")`、`("main","spring","低檔破底翻")`、`("main","fvg","低檔FVG回踩")`、`("main","crt_single","CRT單日長黑")`、`("main","crt_five","CRT五日下跌")`、`("main","momentum","動能突破")`、`("main","breakout","高檔爆量突破")`、`("laoyu","std","老余 標準破底翻")`、`("laoyu","ict","老余 ICT破底翻")`、`("laoyu","swap","老余 互換")`。
  - `available_dates(root: Path) -> list[str]`：`snapshots/*.json`（`status == "confirmed"`）與 `laoyu_signals/laoyu_*.jsonl` 的日期聯集，新到舊。
  - `load_groups(root: Path, day: str) -> list[dict]`：`[{"title": str, "items": [[code, name], ...]}]`，沒有個股的組省略。主程式用 `section` 分組、`sort_metric` 由大到小（None 當 0）；老余跳過 `_type == "run"`，用 `pattern` 分組、`rr` 由大到小。同一組內同代碼只留第一筆。
  - `tags_for(groups, code) -> list[str]`

- [ ] **Step 1: 寫測試**：樣本照 12/11 真實結構（主程式 fvg 兩檔、crt_five 一檔、一個 `status: "draft"` 的日期；老余一行 run＋ict 1519＋std 2606）。斷言：組標題順序 `["低檔FVG回踩","CRT五日下跌","老余 標準破底翻","老余 ICT破底翻"]`；fvg 內依 `sort_metric` 排序；`tags_for(groups, "1519") == ["低檔FVG回踩", "老余 ICT破底翻"]`；`draft` 日期不在 `available_dates`（除非該日有老余檔）；不存在的日期回傳 `[]`。
- [ ] **Step 2:** 執行，確認失敗。
- [ ] **Step 3:** 實作 `sim/signals.py`（壞掉的 JSON 檔跳過，不拋例外）。
- [ ] **Step 4:** 執行測試 → OK。
- [ ] **Step 5:** Commit「模擬下單：讀取推送名單」。

### Task 4: 試算表讀寫

**Files:**
- Create: `training_app/sim/sheet.py`
- Test: `training_app/tests/test_sim_sheet.py`

**Interfaces:**
- Consumes: `sim.rules.Trade`
- Produces（`sim.sheet`）：
  - `HEADER = ["日期","代碼","名稱","型態／理由","備註","買入價","賣出日期","賣出價","報酬率"]`、`OLD_HEADER = ["日期","代碼","型態／理由","備註"]`、`TEST_NAME = "模擬下單_測試"`、`LIVE_NAME = "我的觀察清單"`、`SUBFOLDER = "V2_影子掃描"`
  - `trade_to_row(t: Trade) -> list[str]`：USER_ENTERED 字串：日期 `YYYY/MM/DD`、代碼 `"'"+code`、買入價空值寫 `"待開盤"`、賣出日期 `YYYY/MM/DD` 或 `""`、賣出價（有賣出日沒價格 → `"待收盤"`）、報酬率 `"+7.02%"`／`"-6.94%"`／`""`。價格寫數字字串（不加千分位）。
  - `row_to_trade(row: list[str], rownum: int, today: str) -> Trade | None`：接受試算表匯回的各種格式（`2026/12/11`、`2026-12-11`、`12/11/2026`、`50`→`0050`、`"'2330"`、`"1,234.5"`、`"7.02%"`）；日期或代碼認不出來回傳 None。
  - `class MemoryStore`、`class GoogleSheetStore(sheets, spreadsheet_id)`，同一組方法：`read_rows() -> list[list[str]]`（含表頭）、`append_row(values)`、`update_row(rownum, values)`、`delete_row(rownum)`、`clear_data()`（刪表頭以外全部）、`write_header(values)`、`insert_column(index)`（0 起算）。Google 版用 Sheets v4：`values.get/append/update`（`valueInputOption="USER_ENTERED"`）、`batchUpdate` 的 `deleteDimension`／`insertDimension`，`sheetId` 與分頁名稱由 `spreadsheets.get` 取第一個分頁並快取。
  - `ensure_header(store) -> None`：表頭＝`HEADER` 不動；空白 → 寫 `HEADER`；`OLD_HEADER` → 在索引 2 插一欄再寫 `HEADER`（舊資料不錯位）；其他 → 拋 `ValueError("試算表表頭不符…")`。
  - `open_store(drive, sheets, folder_id, mode, create=True) -> tuple[store, str] | None`：在 `folder_id/V2_影子掃描` 找 `TEST_NAME`（mode `test`）或 `LIVE_NAME`（`live`）；找不到且 `create` → 用 Drive 建立（CSV 表頭轉 Google 試算表，同 `research_v2/shadow/drive.ensure_watchlist` 做法）；`create=False` 找不到回傳 None。回傳前 `ensure_header`；第二個值是 `webViewLink`。
  - `drive_and_sheets(client_id, client_secret, refresh_token) -> tuple`：`drive.file` 範圍的 Credentials，建 `drive v3` 與 `sheets v4`（`cache_discovery=False`）。

- [ ] **Step 1: 寫測試**：
  - 往返：`row_to_trade(trade_to_row(t), 5, today)` 等於原 `t`（`row == 5`），涵蓋待開盤、持有、待收盤、已出場四種。
  - `trade_to_row(Trade(click="2026-12-11", code="0050"))[1] == "'0050"`；`row_to_trade(["2026/12/11","50",...])`.code == `"0050"`。
  - 匯回格式：`["12/11/2026","2330","台積電","x","","2,160","2026/12/11","2,010","-6.94%"]` → buy 2160.0、sell 2010.0、ret -6.94。
  - 空白列、日期是「abc」的列 → None。
  - `ensure_header`：空表 → 表頭＝HEADER；OLD_HEADER 加一列舊資料 `["2026/12/01","2330","突破","備註"]` → 變成 `["2026/12/01","2330","","突破","備註"]`；亂七八糟的表頭 → ValueError。
  - `GoogleSheetStore` 用假的 service 物件（記錄被呼叫的方法與參數）：`delete_row(7)` 送出 `deleteDimension` 的 `startIndex 6, endIndex 7`；`append_row` 用 USER_ENTERED。
- [ ] **Step 2:** 執行，確認失敗。
- [ ] **Step 3:** 實作 `sim/sheet.py`。
- [ ] **Step 4:** 執行測試 → OK。
- [ ] **Step 5:** Commit「模擬下單：試算表讀寫」。

### Task 5: 買賣動作與畫面資料

**Files:**
- Create: `training_app/sim/ledger.py`
- Test: `training_app/tests/test_sim_ledger.py`

**Interfaces:**
- Consumes: Task 2 規則、Task 4 store 與 `row_to_trade`／`trade_to_row`
- Produces（`sim.ledger`）：
  - `class LedgerError(Exception)`（訊息是給使用者看的中文）
  - `load_trades(store, today) -> list[Trade]`
  - `buy(store, code, name, tags, note, now) -> Trade`：先重讀；已持有 → `LedgerError("已持有…")`；`name` 空 → `LedgerError("查不到這個股號…")`；新增一列（`click`＝台灣日期）。
  - `cancel(store, key, now, holidays) -> None`：重讀找 `key`；找不到 → `LedgerError`；不可取消 → `LedgerError("已開盤成交，不能取消")`；刪那一列。
  - `sell(store, key, note, now, holidays, bars) -> Trade`：重讀找 `key`；未成交或已賣出 → `LedgerError`；`sell_date = sell_target_date(now)`、`sell_price = fill_sell(...)`、有價格就算 `ret`；備註用 `append_note`；更新那一列。
  - `refresh_prices(store, now, holidays, get_bars) -> int`：重讀；待開盤／待收盤且 K 棒已出來的補上（含報酬率），回傳更新筆數；某檔 `get_bars` 拋例外就跳過那檔。
  - `reset(store) -> None`（`clear_data`）
  - `trade_views(trades, bars_by_code, now, holidays) -> list[dict]`：每筆 `{"id": f"{click}|{code}", "code","name","tag","note","click","status","fill_date": next_trading_day(click),"buy_date","buy_price","sell_date","sell_price","last","ret","days"}`；持有中 `ret`／`last` 用最新收盤，`days` 用 `holding_days`；沒有 bars 時這三個是 None。
  - `should_handle(event: dict | None, last_seq: int) -> bool`（`event` 有 `seq` 且大於 `last_seq`）

- [ ] **Step 1: 寫測試**（`MemoryStore`＋假 bars＋台灣時間的 `now`）：
  - 買入新增一列且狀態待開盤；同一檔再買 → `LedgerError`；`name=""` → `LedgerError`。
  - 取消：週一 08:59 可以、09:00 → `LedgerError`。
  - **手動插列**：買入後在表頭下方手動插一列別的資料，再 `cancel(key)` → 刪掉的是正確那列（別人那列還在）。
  - 賣出：12/11 晚上賣、有 12/11 K 棒 → 價格與報酬率填好；12/14 盤中賣、沒有 K 棒 → 「待收盤」，之後 `refresh_prices`（bars 加 12/14）→ 補上，回傳 1。
  - `refresh_prices` 某檔 `get_bars` 拋 `OSError` → 其他檔照補、不拋例外。
  - store 寫入拋例外 → `buy` 把例外往上丟（頁面才能顯示錯誤），列數不變。
  - `should_handle({"type":"buy","seq":3}, 3) is False`、`should_handle({"seq":4}, 3) is True`、`should_handle(None, 0) is False`。
  - `trade_views`：持有 1795（121 → 129.5）→ `ret == 7.02`、`days == 1`、`status == "open"`。
- [ ] **Step 2:** 執行，確認失敗。
- [ ] **Step 3:** 實作 `sim/ledger.py`。
- [ ] **Step 4:** 執行全部測試 → OK。
- [ ] **Step 5:** Commit「模擬下單：買賣動作與畫面資料」。

### Task 6: 股價、名稱、假日、漲跌

**Files:**
- Create: `training_app/sim/prices.py`
- Modify: `training_app/requirements.txt`（加 `yfinance>=0.2.40,<1`）
- Test: `training_app/tests/test_sim_prices.py`（patch `sim.prices._get_json`，不連網）

**Interfaces:**
- Produces（`sim.prices`），全部只用 stdlib 連網（`urllib.request`，timeout 20 秒），經由 `_get_json(url) -> dict | list`：
  - `fetch_bars(code, end, years=5, token="") -> dict`：FinMind `TaiwanStockPrice`，`start_date = end − (years×365＋120 天)`；過濾 `open <= 0` 或 `Trading_Volume <= 0`；量換成張（÷1000 四捨五入）；`max/min` 對應 `h/l`。FinMind 失敗或空 → 試 yfinance（`{code}.TW` 再 `{code}.TWO`，`auto_adjust=False`，沒裝就跳過）→ 還是沒有回傳空的 bars（各 list 為空）。
  - `fetch_names(token="") -> dict[str, str]`：FinMind `TaiwanStockInfo` 的 `stock_id → stock_name`。
  - `fetch_holidays(year) -> set[str]`：證交所 `https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json`，判斷休市的文字規則照 `pattern_scanner_stage1_integrated.get_market_closure_reason`（「市場無交易」，或含「放假／補假」但不含「開始交易／最後交易／補行上班」）；失敗回傳空集合。
  - `fetch_changes() -> dict[str, float]`：證交所 `openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL`（`Code`、`ClosingPrice`、`Change`）＋櫃買 `tpex_mainboard_daily_close_quotes`（`SecuritiesCompanyCode`、`Close`、`Change`）；漲跌幅＝`Change ÷ (Close − Change) × 100`；認不出來的列跳過；整個失敗回傳 `{}`。
- [ ] **Step 1: 寫測試**：FinMind 假回應三列（一列 open=0）→ 兩根 K 棒、量 9726 張；FinMind 拋 `OSError` 且沒有 yfinance → 空 bars 不拋例外；假日表兩列（「元旦」放假、「開始交易日」）→ 只有前者；`fetch_changes` 假回應 `{"Code":"1519","ClosingPrice":"483.00","Change":"+10.00"}` → `round(x, 2) == 2.11`。
- [ ] **Step 2:** 執行，確認失敗。
- [ ] **Step 3:** 實作 `sim/prices.py`。
- [ ] **Step 4:** 執行測試 → OK；再實際連網跑一次 `PYTHONPATH=training_app python -c "from sim.prices import fetch_bars; b=fetch_bars('1519','2026-12-11'); print(len(b['d']), b['d'][-1])"` → 約 1200 根、最後一天 `2026-12-11`。
- [ ] **Step 5:** Commit「模擬下單：股價與市場資料」。

### Task 7: 畫面元件與模擬下單頁

**Files:**
- Create: `training_app/sim/component/index.html`（改寫自示意圖）
- Create: `training_app/sim/ui.py`
- Modify: `training_app/sim_page.py`

**Interfaces:**
- Consumes: Task 3 `available_dates/load_groups/tags_for`、Task 4 `drive_and_sheets/open_store/MemoryStore/ensure_header`、Task 5 全部、Task 6 全部。
- Produces：`sim.ui.sim_desk(args: dict, key: str = "sim_desk") -> dict | None`（`components.declare_component("sim_desk", path=<component 資料夾>)`）。
- 元件輸入 `args`（Python → 元件）：
  `{"mode": "test"|"live"|"demo", "sheet_url": str, "today": str, "next_open": str, "sell_date": str, "dates": [str], "day": str, "groups": [{"title", "items": [[code, name, chg|null]]}], "trades": [trade_views 的 dict], "focus": {"code", "name", "tags": [str], "bars": Bars} | null, "notice": str|null, "error": str|null}`
- 元件輸出（元件 → Python），每次動作 `seq` 加 1：
  `{"seq", "type": "focus", "code"}`、`{"seq","type":"day","day"}`、`{"seq","type":"buy","code","note"}`、`{"seq","type":"cancel","id"}`、`{"seq","type":"sell","id","note"}`、`{"seq","type":"reset"}`

- [ ] **Step 1: 元件 `index.html`**：照示意圖的版面、CSS（容器查詢 ≥1000px 並排、≤999px 上方名單、≤600px 手機）、K 線（lightweight-charts 4.1.3 三格同步、範圍按鈕、標記）與確認視窗；改動處：
  - 拿掉示意圖的灰色預覽列、「型態訓練｜模擬下單」導覽（改由 Streamlit 上方選單提供）、`fetch('data.json')`、底部試算表預覽；狀態徽章依 `mode`（test：「測試模式」＋重置鈕；live：無；demo：「示範模式：尚未設定 Google 授權，不會寫入」），加一個「打開試算表」連結（`sheet_url`）。
  - 資料改從 `streamlit:render` 事件的 `args` 來；按鈕不再改本地狀態，改送上面的事件；`notice`／`error` 顯示成 toast／紅色提示列。
  - 每個代碼的 bars 在元件內快取；點到沒有快取的代碼才送 `focus`。
  - 通訊協定：載入送 `{isStreamlitMessage: true, type: "streamlit:componentReady", apiVersion: 1}`；送值 `type: "streamlit:setComponentValue", value, dataType: "json"`；高度 `type: "streamlit:setFrameHeight", height`：寬度 ≥1000 時＝`(window.parent.innerHeight，讀不到用 820) − 72`，否則＝`document.documentElement.scrollHeight`（ResizeObserver 追蹤）。依 render 事件的 `theme.base` 設 `data-theme`。
- [ ] **Step 2: `sim/ui.py`**：`sim_desk(args, key)` 就是 `_component(args=args, key=key, default=None)`。
- [ ] **Step 3: `sim_page.py`** 組裝流程（`st.cache_data`：bars 依「代碼＋台灣日期」快取 6 小時；名稱、假日、漲跌各 6 小時；store 用 `st.cache_resource`）：
  1. 讀密鑰（同 `train_page.secret` 的寫法）；四個 Google 值都有 → `open_store(..., mode=SIM_SHEET_MODE)`；缺任何一個 → `mode="demo"`，`MemoryStore` 放 `st.session_state`。`open_store` 拋例外 → `error` 帶訊息、改用 demo store。
  2. 取元件上一次的值 `ev = st.session_state.get("sim_desk")`；`should_handle(ev, st.session_state.get("sim_seq", 0))` 才處理，處理完記下 `seq`。`buy`（名稱優先用推送名單，其次 `fetch_names`，查不到就 `LedgerError`）、`cancel`、`sell`（先取 bars）、`reset`（只有 `mode == "test"` 或 `"demo"` 才執行）、`day`、`focus`。`LedgerError` 與其他例外都變成 `error` 字串，成功變成 `notice`（例：「已買入 1519 華城：12/14（一）開盤價成交，已寫入試算表」）。
  3. `refresh_prices(store, now, holidays, get_bars)`（只對待成交的列），`load_trades`，取所有未出場代碼與焦點代碼的 bars，`trade_views`，組 `args` 呼叫 `sim_desk`。
  4. 焦點預設：今日訊號第一檔；`focus` 事件的代碼不在名單也可以（搜尋），bars 為空時 `error="查不到 {code} 的股價資料"`。
- [ ] **Step 4: 本機驗證**（不設定 Google 密鑰 → 示範模式）：`streamlit run training_app/app.py --server.headless true --server.port 8601`，用 Playwright 開 `http://localhost:8601/sim`，在 1180×820、820×1180、390×844 三種尺寸截圖（deviceScaleFactor 1），自己看過：橫放並排、直放上方名單、手機精簡，K 線三格都有高度、沒有橫向捲動。再依序點：選一檔 → 買入 → 庫存出現「待開盤」→ 取消 → 再買另一檔 → 重置。console 沒有錯誤。
- [ ] **Step 5:** 執行全部單元測試 → OK；`python -m compileall -q training_app` → 無輸出。
- [ ] **Step 6:** Commit「模擬下單：畫面元件與頁面」。

### Task 8: 15:40 影子掃描補價格

**Files:**
- Create: `training_app/sim/fill_job.py`
- Modify: `.github/workflows/shadow_scan.yml`（「LINE 通知」之後、「Push shadow-signals」之前加一步）
- Test: `training_app/tests/test_sim_fill_job.py`

**Interfaces:**
- Consumes: `sheet.drive_and_sheets/open_store(create=False)`、`ledger.refresh_prices`、`prices.fetch_bars/fetch_holidays`
- Produces: `python -m sim.fill_job --parent FOLDER_ID`（需 `PYTHONPATH=training_app`），`main(argv, services=None, get_bars=None, now=None) -> int`：對 `test`、`live` 兩張表（不存在就跳過、不建立）各跑一次 `refresh_prices`，印出「模擬下單_測試：補 N 筆」；任何一張失敗就印錯誤、繼續下一張，回傳 0。

- [ ] **Step 1: 寫測試**：用假的 `services`（`open_store` patch 成回傳兩個 `MemoryStore`，其中測試表有一筆待開盤）＋假 `get_bars` → 呼叫 `main(["--parent","X"], ...)` 回傳 0、那一列補上買入價；`open_store` 對 live 拋例外 → 仍回傳 0、測試表照補。
- [ ] **Step 2:** 執行，確認失敗。
- [ ] **Step 3:** 實作 `fill_job.py`；workflow 新步驟：

```yaml
      - name: 模擬下單：補試算表價格
        continue-on-error: true
        env:
          TW_VOLUME_GDRIVE_CLIENT_ID: ${{ secrets.TW_VOLUME_GDRIVE_CLIENT_ID }}
          TW_VOLUME_GDRIVE_CLIENT_SECRET: ${{ secrets.TW_VOLUME_GDRIVE_CLIENT_SECRET }}
          TW_VOLUME_GDRIVE_REFRESH_TOKEN: ${{ secrets.TW_VOLUME_GDRIVE_REFRESH_TOKEN }}
        run: PYTHONPATH=training_app python -m sim.fill_job --parent "${{ vars.TW_VOLUME_GDRIVE_FOLDER_ID }}"
```

- [ ] **Step 4:** 執行全部測試 → OK；`python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/shadow_scan.yml'))"` → 無錯誤。
- [ ] **Step 5:** Commit「影子掃描：每天補模擬下單試算表價格」。

### Task 9: 文件與整體驗證

**Files:**
- Modify: `README.md`（「維運原則」之後加一小節「模擬下單頁（2026-12-12 起）」：用途、資料來源、測試／正式切換、設定文件連結）
- Modify: `training_app/README.md`（開頭加一行：App 現在有兩頁，模擬下單說明見 `SIM_TRADING_SETUP_ZH.md` 與設計文件）

- [ ] **Step 1:** 寫兩段文件（不重複設計文件內容，只放連結與一句話用途）。
- [ ] **Step 2:** 全部驗證：`python -m unittest discover -s training_app/tests -p 'test_*.py'` → OK；`python -m compileall -q training_app` → 無輸出；`python -m pytest -q research_v2/shadow` → 與改之前相同結果（確認沒動到影子掃描）。
- [ ] **Step 3:** 對照設計文件第 2～8 節逐條確認都有對應實作，列出沒做到的（應為無）。
- [ ] **Step 4:** Commit「模擬下單：文件」並 push 到 `claude/friendly-bohr-7p61ao`。
