# 老余破底翻（標準／ICT）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增標準破底翻、ICT破底翻偵測，盤中盤後附加在主程式 LINE、盤後另發詳細訊息並存檔，15:40 影子掃描追蹤績效（含達標後留一半的多種出場）。

**Architecture:** `laoyu_shadow.py` 是獨立模組（偵測＋訊息文字＋存檔），主程式只加幾行呼叫；`research_v2/shadow/laoyu_track.py` 讀存檔做結構出場追蹤，並把訊號併入既有外部追蹤；`shadow_notify.py` 週報加一段。

**Tech Stack:** Python 3.11、numpy、pandas、pytest、GitHub Actions。

**Spec:** `docs/superpowers/specs/2026-12-06-laoyu-breakdown-design.md`

## Global Constraints

- `check_spring`、`scan_stock`、既有區塊、`SNAPSHOT_BUFFER`／正式快照內容不得改變。
- 新型態不要求爆量；`has_surge` 只記錄。
- 模組任何例外都不能讓主程式中斷（try/except、印一行訊息）。
- 環境變數開關 `LAOYU_SHADOW`（預設 `"1"`）。
- 紀錄資料夾 `laoyu_signals/`，檔名 `laoyu_YYYY-MM-DD.jsonl`；只在收盤模式且 ≥ `SNAPSHOT_AFTER` 時寫，已存在則不寫、不發詳細訊息。
- 名稱：`laoyu_std`＝標準破底翻、`laoyu_ict`＝ICT破底翻。

## Review Focus

- 主程式 df 有重複日期或未排序 → 模組自行排序去重，不丟例外。
- 同一結構連續幾天在黃圈 → 只有第一根停頓 K 發訊號（測試：下一天不再觸發）。
- 一天跑兩次盤後 → 第二次不重發詳細訊息、不覆蓋紀錄。
- 訊號後缺資料／停牌 → 追蹤狀態 PENDING／OPEN，不崩潰。
- 達標同日又跌回成本 → 保本停損隔天才生效。

---

### Task 1: 偵測模組 `laoyu_shadow.py`

**Files:** Create `laoyu_shadow.py`; Test `tests/test_laoyu_shadow.py`

**Interfaces — Produces:**
- `pause_type(o, h, l, c, k, atr_k) -> str | None`（六種代號，見 spec §2）
- `detect_laoyu(df, p=None, mode="close", est_volume=None) -> list[dict]`，dict 含 `strategy`、`pattern`（"std"/"ict"）、`label`、`signal_date`、`entry`、`stop`、`target_1to1`、`one_r`、`rr`、`right_high`、`break_low`、`pause_type`、`retrace`、`retrace_band`、`pos52`、`has_surge` 等
- `BUFFER: list`、`reset()`、`scan(code, name, df, mode, est_volume, extra=None) -> list`
- `report_block(max_per_section=10) -> str`、`detail_message(trade_date) -> str | None`
- `save_records(folder, trade_date, run_at) -> str | None`（檔案已存在回傳 None）

- [ ] 測試：書籤形狀 → std 在黃圈附近觸發；ICT-only 形狀 → 只有 ict；右高未過藍圈 → 無 ict；破太深 → 無 std；1:3 範例；六種停頓 K 與實體黑K 分類；實體黑K 進區當天不發、隔天停頓K才發；`save_records` 第二次回傳 None；`report_block` 格式 `• 代碼 名稱   [35% / 1:3.0]`。
- [ ] 實作（以使用者提供的草稿為基礎：`_yellow` 改用 `pause_type`；ICT 下限改為下紅圈、黃圈 50%；記錄 retrace）。
- [ ] `python -m pytest -q tests/test_laoyu_shadow.py` 全過；commit。

### Task 2: 主程式接線＋workflow 保存

**Files:** Modify `pattern_scanner_stage1_integrated.py`（import、`main()` 清空、迴圈呼叫、報告附加、盤後存檔與詳細訊息）、`.github/workflows/stock_scanner_integrated.yml`（保存步驟加 `laoyu_signals/`）

- [ ] 驗證：以假資料 monkeypatch 跑 `main()`，`LAOYU_SHADOW=0` 時報告文字與快照和改動前一致；`=1` 時只在報告最後多兩區塊；模組丟例外時主程式照常完成。
- [ ] commit。

### Task 3: 影子追蹤 `research_v2/shadow/laoyu_track.py`

**Interfaces — Produces:**
- `load_records(folder) -> pd.DataFrame`
- `laoyu_ext_signals(records) -> pd.DataFrame`（EXT_COLS，source＝`主程式｜標準破底翻`／`主程式｜ICT破底翻`）
- `simulate(O, H, L, C, A, i, entry, stop, target, one_r, swing_lows, k1_full_day) -> dict`（各出場代號的 sells、狀態、報酬）
- `track_laoyu(records, panel) -> pd.DataFrame`（寫 `laoyu_positions.csv`）

- [ ] 測試：停損先到 → STOP、所有變體同值；達標後各變體（T2R、EMA、LOW3、ATR、SWING、ALL1）出場正確；達標同日跌回不觸發保本；資料不足 → OPEN／PENDING。
- [ ] `run.py` 呼叫：把 laoyu 訊號併入外部追蹤、輸出 `laoyu_positions.csv`；週報（文字＋PDF）加一段；workflow 上傳清單加檔；commit。

### Task 4: LINE 格式預覽

- [ ] `laoyu_shadow.preview_messages()` 產生範例訊息；`shadow_scan.yml` 加 `preview_laoyu` 輸入（yes 時只發預覽、其他步驟全跳過）。
- [ ] 推分支後以 workflow_dispatch（ref＝本分支）觸發一次，確認使用者收到。
