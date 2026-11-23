# V1.3｜FinMind Free 共用 Token 額度加速與研究 PDF 全黑文字（2026-11-23）

## 為什麼舊版每批只有 20 次？
- FinMind 官方註冊 Free Token 公告每小時 **600 次**請求，而舊歷史 pilot 另外硬編碼 `15 個股 + 5 指數日 = 20`，是對尚未經真實重播／備份確認的初期 pilot 的保守限制，並非帳號不能使用其餘 580 次。
- 正式來源與研究 workflow 共用同一 Token；帳號每小時 600 次是**總量**，不是各 GitHub Action 各自可用 600 次。原時間表還有每日增量 510 GET、其他已有資料來源流程，不能無條件跑到 600。
- 舊股票來源 collector 僅依自身 3600 秒時間戳/單批限制；它不能發現同一帳號其它 Actions 已消耗的額度。因此單純把 20 改 500 不安全。

## 本次研究專用修正
- 歷史股票批次 `375` + 歷史一般 **TAIEX 價格指數**單日批次 `125`，合計**最高 500 次**，預留帳號至少 **100 次**（根據查到的即時額度及本批每20次重新查詢，不保證其它並發使用者絕不搶用）。
- 股票 collector 新增可選 `quota_reader`；舊來源 workflow 2017–2019／隔離的 2016 階段才會注入 FinMind Token 的 live `get_quota_usage`。每20筆進行實際 `user_count/api_request_limit` 驗證，先預留下一小批＋100額度。異常、查詢失敗、保留額度不足即 **fail closed**，只保存已成功的合法來源原始 JSON SHA/狀態/QA，不補作憑空請求。其它原本研究 collector 不強制增加新的 quota 讀取。
- 歷史指數 source-only 收集上限從5提高至125，保留每20筆檢查及將共享 Token 的 `QUOTA_SAFETY_BUFFER` 暫時設為100；離開 isolation context 後還原原值。不得修改日常專用 index collector 的其它可用額度。
- 既有 repo-idle 等待、Google Drive OAuth preflight、有效且SHA驗證之續傳 checkpoint、每批源檔 hash/QA、正式 PIT 拒絕 gate、14天 GitHub artifacts 及永久私人 Drive 原始 JSON/狀態/QA 備份全部保留。GitHub hourly:53 UTC schedule best-effort，**不要**把最大500當成必下載500；下載速度取決於令牌實時使用/網絡與 API。
- Workflow job timeout 60 分鐘以涵蓋更長的來源請求與私有備份；資料斷點不能憑本次 PR 推斷已完成。每日正式 scanner/LINE/Kronos/Secrets/券商不修改，無批次重抓已完成2020–26資料。

## 報告排版
- `research_backtest/v13_research_pdf_publisher.py` 所有標題、節標、段落與來源 SHA 文字均強制 **#000000**，不再用藏藍色。
- 最近一份「2016～2026 當年熱門產業新聞研究」另以原有 HTML 全文重新渲染全黑文字、灰底淺色表頭；4頁與內容、連結不變，PyMuPDF逐頁可見文字 color==0。
- 新全黑 PDF：[私人 Google Drive](https://drive.google.com/file/d/1_08g3zVRmtJda9eS8o9XwJykiyva7OJ4/view)；舊 PDF 未覆寫，兩者均可溯源。後續自製的其它研究 PDF 也應全部設黑字，包括標題、圖說、數字、連結，確保高對比閱讀。

## 驗證與可能風險
1. 無網路合成測試：Token 已用 499/600→第1批 STOP；起始低用量→20個GET後其它工作先占掉餘額→第2批 STOP；quota查詢錯誤→0 GET；低方案 300/h 不硬套 600；空 source JSON 可正常保存/回放 SHA。
2. 單一失敗只影響研究批次，不會跳過 quota safety，也不會破壞以前的來源。
3. **資源與時段風險：**其它 Actions 可能在歷史批次中途啟動，FinMind 帳號共用額度，不可完全排除競爭。源 API/慢網路仍可能導致停機，應繼續看實際 GitHub Action run、源 SHA、原始檔及日常增量品質。
4. **研究績效仍未驗證：**本次只改採集效率和 PDF 排版，不代表 2016–2026 股票普通股逐日 PIT、指數官方日收盤、公司權益或爆量×熱門產業策略已有正績效。

官方參考：https://finmind.github.io/Pricing/ ，https://finmind.github.io/api_usage_count/ 。
