# 台股大盤研究回測 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 2000–2026 比較 0050、0050 正 2、台指期的 7 種做法（含使用者的切換法），報告年化報酬、回落、套牢期與分段表現。

**Spec:** `docs/superpowers/specs/2026-12-02-index-research-design.md`

## Global Constraints

- 訊號只用 T 日收盤；T+1 日收盤成交 → 新權重從 T+2 的日報酬開始生效（`shift(2)`）。
- 起始 2000-01-04（1999 資料作 EMA 暖機）。
- 標的日報酬（`instruments.py`）：
  - 報酬指數：2003 起用官方加權股價報酬指數；之前 = 價格指數日報酬 + 3.4%／252（2003–2007 實測平均殖利率，揭露為假設）。
  - 0050：2003-06-30 起實際（含息還原）；之前 = 報酬指數 − 0.43%／252（內扣費用）。
  - 正 2：2014-10-31 起實際（含 2026-03-31 分割還原）；之前 = 2 × 報酬指數 − (1.0% 管理費 + 1.0% 資金成本)／252，並用 2014–2026 重疊期比較模擬誤差。
  - 台指期：近月連續序列實際日報酬；期貨部位的保證金現金賺現金利率。
  - 現金利率 1.0%／年（假設）。
- 成本：ETF 買 0.1425%×0.28、賣 0.1425%×0.28＋證交稅 0.1%；台指期每次調整 0.004%（期交稅）＋0.01% 滑價；每月換倉另計一次。
- 權重在兩次交易之間隨價格漂移（不是每天自動再平衡），交易時按目標權重調整並扣成本。
- 指標：年化、最大回落、最長套牢交易日、最差年度、年化÷最大回落、使用槓桿時間比例；分 2000–02、2003–09、2010–19、2020–26。

## Tasks

1. `instruments.py`：`daily_returns(series_df) -> DataFrame[date, r_tr, r_50, r_l2, r_tx, r_cash]`＋模擬誤差報告。測試：上市前後拼接正確、分割日報酬不出現 −95%。
2. `engine.py`：`simulate(returns, target_weights, trade_mask, costs) -> DataFrame[date, equity, weights, turnover]`；`metrics(equity) -> dict`。測試：100% 現金 → 只有利率；權重漂移；交易成本扣除；shift(2) 生效時點。
3. `strategies.py`：7 種做法產生 target_weights／trade_mask；第 3 種參數網格（觸發 5 種 × 比例 3 種 × 轉回 3 種 ＋ 保護 10%）。測試：觸發與轉回時點正確、保護出清。
4. `study.py`＋報告：全期與分段表、參數網格全列、逐年滾動選參數（每年用過去 ≥5 年挑最佳年化÷回落，套用到下一年）。PDF、Drive、PR。
