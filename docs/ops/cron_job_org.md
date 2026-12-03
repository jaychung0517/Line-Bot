# 用 cron-job.org 觸發 GitHub Actions

> 原則：GitHub 內建排程（`schedule:`）會延遲甚至漏跑，所有需要準時的 workflow 一律由 cron-job.org 外部觸發。

## 目前的外部觸發

| 工作 | workflow 檔 | 時間（台灣，週一～五） |
|---|---|---|
| 主選股程式 | `stock_scanner_integrated.yml` | 09:35、10:35、11:35、12:35、13:35 |
| 影子掃描 | `shadow_scan.yml` | 15:40 |

## 新增一個觸發（以影子掃描為例）

最簡單的方式：在 cron-job.org 把主選股程式那個工作**複製（Clone）一份**，只改下面幾個地方。

1. **標題**：`Line-Bot 影子掃描`
2. **URL**：
   ```
   https://api.github.com/repos/jaychung0517/Line-Bot/actions/workflows/shadow_scan.yml/dispatches
   ```
   （主選股程式的 URL 是同樣格式，只是檔名不同）
3. **執行時間**：自訂（Custom）→ 每週一到週五、15 點、40 分；時區 **Asia/Taipei**。
4. **進階（Advanced）**，和主選股程式的設定相同：
   - 請求方式（Request method）：`POST`
   - 標頭（Headers）：
     - `Accept: application/vnd.github+json`
     - `Authorization: Bearer <你的 GitHub 權杖>`（沿用主選股程式那一組）
     - `X-GitHub-Api-Version: 2022-11-28`
   - 請求內容（Request body）：
     ```json
     {"ref": "main"}
     ```
5. 儲存後按「立即執行（Run now / Test run）」。回應碼 **204** 表示成功；到 GitHub 的 Actions 頁面應該會看到一筆 `workflow_dispatch` 執行。

## 常見問題

- **回應 401／403**：權杖過期或權限不足。細粒度權杖需要這個 repo 的 **Actions：Read and write**。
- **回應 404**：URL 檔名打錯，或 workflow 還沒合併進 `main`。
- **回應 422**：請求內容不是 `{"ref": "main"}`。
- **重複觸發沒關係**：影子掃描只會補掃尚未掃過的交易日，同一天跑兩次不會重複記錄。
- 休市日也觸發沒關係：程式會判斷沒有當天行情，只記錄狀態。
