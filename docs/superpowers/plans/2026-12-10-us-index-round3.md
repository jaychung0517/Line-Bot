# 美股大盤研究第三輪 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** 產出第三輪報告：平日 1 倍、修正現金、底部 1 倍＋3 倍，756 組全部一起逐年滾動。
**Spec:** `docs/superpowers/specs/2026-12-10-us-index-round3-design.md`

## Global Constraints
- 不改 `research_index/`、`index_strategy.py`、`tests/`；第一、二輪報告數字不得改變（重跑後 diff 為空）。
- 挑選主依據：年化 ÷ max(|回落|, 1)。

## Review Focus
1. E 介於 0～1（理論上不會出現，但換算要正確：1 倍＝E，其餘現金）。
2. 向量化 walk_forward 與原本逐年 `metrics` 版本選中結果完全相同。
3. 某年沒有候選滿 5 年 → 跳過；全部跳過 → 回傳空表而非報錯。

### Task 1：曝險換算 1 倍＋3 倍、run 支援 mix
- [ ] 測試 `test_to_weights_1x3x`：E＝1 → (1,0,0,0)；E＝2 → (0.5,0,0.5,0)；E＝2.5 → (0.25,0,0.75,0)；E＝3 → (0,0,1,0)；E＝0 → 全現金；E＝0.5 → (0.5,0,0,0.5)；E＞3 → ValueError。
- [ ] 測試 `test_run_mix_1x3x`：`run(rets, Params(use_i=False, bottom_lever=3.0), 3, start, mix="1x3x")` 的 `w_2x` 全為 0。
- [ ] 實作 `signals.to_weights_1x3x(e) -> DataFrame`、`evaluate.run(..., mix="ladder")`（"ladder" 為原行為）。
- [ ] 全部測試通過、commit。

### Task 2：向量化 walk_forward
- [ ] 測試 `test_walk_forward_fast_matches_metrics`：隨機 30 條曲線（不同長度起點相同）×12 年，新版選中表與用 `research_index.engine.metrics` 逐一計算的參考實作完全相同（兩種 score）。
- [ ] 測試 `test_walk_forward_all_skipped_returns_empty`。
- [ ] 實作：預先把每條曲線轉成 numpy 與年份界線；cagr ＝ (eq[-1]/eq[0])^(252/n) − 1（同 metrics）；回落 ＝ min(eq/累積最高 − 1)。若曲線有 `w_3x` 欄，串接曲線帶出 `w_3x`。
- [ ] 重跑 study2，報告 diff 為空；commit。

### Task 3：study3 報告
- [ ] 測試 `test_grid_size`：`study3.combos()` 長度 756，且每組 `use_i=False`。
- [ ] 實作 `study3.py`（`python -m research_us.study3 --raw RAW --out-dir research_us/reports`），內容依設計 §4；第二輪對照用 `study2.stages` 的第 3 階段曲線以「年化÷回落」逐年滾動。
- [ ] 執行（背景，約 10 分鐘），檢查無 NaN、每年都有選中值。
- [ ] 寫 `us_r3_summary_20261210.md`；全部測試通過；commit、push。
