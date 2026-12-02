# GitHub Actions Workflow 清單（2026-12-01 整理）

這份清單記錄每個 workflow 的用途和使用狀態，方便日後全部程式完善後再一次清理。
最後執行時間依 GitHub Actions 紀錄查核。

## 使用中

| 檔案 | 用途 | 觸發方式 | 備註 |
|---|---|---|---|
| `stock_scanner_integrated.yml` | **正式選股程式**（`pattern_scanner_stage1_integrated.py`），盤中／盤後掃描、LINE 推播、盤後快照 | cron-job.org 以 `workflow_dispatch` 觸發；也監聽 `repository_dispatch: test-scanner` | 不可更動 |
| `daily_etf_alert.yml` | ETF 預測 LINE 提醒（`etf_predictor_line.py`） | `workflow_dispatch`（外部排程） | 2026-11-30 仍有執行 |
| `training_gallery_checks.yml` | 副線訓練 App（`training_app/`）測試 | PR、手動 | |
| `research_v2_build_dataset.yml` | 研究 V2：從 Drive 讀取 33 包個股原始行情合併成 parquet，抓 FinMind／OpenAPI 輔助資料，輸出 Actions artifact | 研究分支 push、手動 | 只讀既有封存，FinMind 約 9 次請求 |

## 保留但待日後檢討

| 檔案 | 用途 | 最後執行 | 為何保留 |
|---|---|---|---|
| `tw_volume_p0_licensed_ogd_daily_snapshot.yml` | 每日抓證交所／櫃買政府開放資料的最新一日全市場行情，存成 Actions artifact | 2026-11-28（週二～六排程） | GPT 停止研究時標為「每日官方行情備份」保留。只存 artifact（有保存期限），未寫入 Drive |
| `scanner.yml` | 舊版選股程式（`pattern_scanner.py`），監聽 `repository_dispatch: trigger-scanner` | 2026-10-29 | 早期版本，之後未再執行。確認無外部觸發後可刪 |
| `stock_scanner_test_fixed.yml` | 舊版選股程式（`pattern_scanner_stage1_optimized.py`），監聽 `repository_dispatch: test-scanner` | 2026-11-02 | 與正式版監聽**同一個** `test-scanner` 事件；若外部改回 repository_dispatch 會同時跑兩次、推播兩次 LINE。README 部署說明已建議停用或移除 |

## 已移除（研究分支 `claude/eager-ramanujan-njnk02`，合併 main 後生效）

- 86 個 `tw_volume_*.yml`、3 個 `v13_*.yml`：GPT 設置的 V1.3 資料收集、逐列官方佐證驗收、一次性探針與監控排程。絕大多數只在 2026-11-11～11-13 執行一次。資料已收集完成（4,898,649 列），改由 `research_v2/` 以排除規則驗收。
- 研究用 Python 程式（`research_backtest/`、`research_market_daily/`）保留；舊 workflow 檔可從 git 歷史還原。
- 2026-12-01 已在 GitHub 上手動停用仍在排程的兩個：`tw_volume_v13_finmind_2017_2019_pilot.yml`（每小時 :53 歷史收集器，收集已完成、只空跑）、`tw_volume_v13_finmind_free_taiex_historical_source.yml`（大盤歷史收集器，11/28–29 連續失敗）。`v13_continuous_data_qa.yml`、`v13_market_daily_recovery.yml` 已由使用者手動停用。
