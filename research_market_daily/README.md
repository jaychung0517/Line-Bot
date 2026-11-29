# V1.3 大盤日線恢復與全期資料品質驗收

研究期間為 2016/01/01 至 2026/11/15，最後交易日為 11/13。Actions 的「V1.3 TAIEX daily recovery and full-period data QA」支援在 main 手動執行，合併本目錄的變更也會立即執行。PR 只執行離線 CI。

每批從 Drive 逐檔讀回，驗證 ZIP、成員 SHA256、原始批次清單與累積 state，再輸出每日資料及逐代碼例外。sources.json 只記錄已核實的原始封存名稱、來源批次及雜湊，沒有行情、憑證或固定 Artifact ID。Drive 備份皆新增版本，成功讀回整包 SHA256 才接續下一批。中斷後重跑同一個 workflow 即可恢復。完整 checkpoint 的 quality.json 列出官方核對日、價差、缺歷史原檔月份、個股未定身分及品質異常。daily.csv 同時保留來源候選與官方 OHLC。

原始日曆可從 Drive、既有快取或缺檔時一次 FinMind TradingDate 請求恢復。新回覆在指定日期範圍的日期集合必須符合原始日曆指紋。每批查共用用量，請求日曆前再次查；同帳號用量加本次請求不得超過 550，且保留服務商上限的 50 次額度。批次重播僅讀既有個股與指數原檔，沒有向供應商重新請求這些行情的程式路徑。

## 官方核對原件

本流程使用證交所開放 API 的 MI_5MINS_HIST（資料集 11755，日開高低收）與 FMTQIK（資料集 11672，每日實際成交及加權收盤），依政府資料開放授權條款第 1 版使用，提供機關為金管會證期局／臺灣證券交易所。原始回覆及 SHA 隨 checkpoint 保存，輸出按研究截止日過濾。現行月份資源只能佐證其實際收錄日期。

歷史授權匯出可由同一個 Drive 資料夾加入 TW-V13-MarketOfficial-YYYY-MM-v1.zip。每個月份內含交易所原始 CSV 或 JSON，以及 manifest.json。兩個資料集各自記錄原始網址、實際涵蓋至哪一日、成員名稱、成員 SHA256。授權或人工下載紀錄應可追溯。範例結構如下。

```json
{
  "month": "2016-01",
  "publisher": "TWSE",
  "index_kind": "TAIEX_PRICE",
  "permission_reference": "原始授權或下載憑據",
  "price": {"url": "https://www.twse.com.tw/indicesReport/MI_5MINS_HIST", "member": "prices.csv", "sha256": "實際原檔的SHA256", "through": "2016-01-31"},
  "sessions": {"url": "https://www.twse.com.tw/exchangeReport/FMTQIK", "member": "market.csv", "sha256": "實際原檔的SHA256", "through": "2016-01-31"}
}
```

離線驗收將實際成交日期、官方 OHLC、來源候選日期／價位逐日對帳。股票無行情須另查當期上市櫃身分，零價量、停牌、公司行動與還原仍須正式證據。資料作業結束後停在驗收結果，策略分析與大型回測須由使用者另外批准。

## 2026/11/29 歷史官方補證

舊來源流程 #46123914396、#46222009162 同在 TradingDate／checkpoint 還原步驟收到 HTTP 404。#46215995850 和 #46233740768 的 Actions 產物與 Drive 各自五個檔案逐位元組相同，實際都只有 10 個官方原檔雙源日，61 批原始封存皆已處理。原邏輯僅自動讀最近一個月；歷史匯入清單空白，再觸發只會重寫相同覆蓋率。兩條無增量路徑停止重試。

新增 `research_market_daily.official_evidence`，接續已校驗的 Drive checkpoint。新版按年度逐日核對證交所 Fact Book #2.03 歷年一般加權價格指數的交易日期與收盤，另編入 2026 年可查的《加權指數歷史資料》與《每日市場成交資訊》。用途與覆蓋不同：年報日表只可核對日期及收盤；網站報表表格可核對相應欄位，原始 CSV／JSON 擷取另計。逐日相差超過 0.02 點列出，不推測休市日。文字擷取件 SHA 只驗證保存的擷取件，官方 CSV／JSON 位元組原件逐檔另計。資料只保留在私人研究夾。

本輪交易日期及收盤相符 2,530／2,646，兩份每日報表均可比對 71／2,646（含原件 10 日），開高低收表覆蓋 92 日，日期和價格比對未見差異。年報上市／終止上市表新增 297 筆有日期的事件，覆蓋 247 個零行情代碼中的 84 個，整體上市櫃普通股歷史區間仍待查。盤中暫停、換股公告對上 4 段缺行情、21 交易日，包含 1 個 ETF 排除案例、1 個櫃買中心公告及 2 個公告轉載待原件。另核對上市股利決議 1,278 筆、原始 SHA `7c36f16118d5a42cadf8fa9e859a3f6d599a0961e8bc724e021c8ae532af0999`，待補除權息基準日、實際發放、股數及每股現金。全期驗收仍待補資料。FinMind 新行情請求 0 次。

下一批官方原始檔以此前的 `TW-V13-MarketOfficial-YYYY-MM-v1.zip` 格式進入 Google Drive，歷史匯出必須保有查詢月份、來源、授權及未改動的原件。任何現行上市櫃名錄僅能作查找線索。資料作業的結果不啟動策略研究。

## 2026/11/29 追加驗收：2026 年大盤開高低收全數核對

使用者提交證交所 2026/06 加權股價指數原始 CSV `MI_5MINS_HIST (6).csv`，原檔 CP950、1,395 位元組、SHA256 `264492eb85d97395d0e35bfa43d586b173592d7f597d6982f3db57948e4737da`。依 [加權股價指數月報](https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?date=20260601&response=csv)、[每日市場成交表](https://www.twse.com.tw/exchangeReport/FMTQIK?date=20260630&response=html) 的既有封存及原始行情逐日核對，6/01–6/30 同為 21 日，全部價欄最大差 0.00 點。本月證據為價格 CSV 原件及成交網頁報表。成對原件維持 126 日。

| 項目 | 本次核實 |
|---|---|
| 原始行情 | 大盤 2,646／2,646 日，個股四個期間各 2,176／2,176 份來源回覆 |
| 官方交易日與收盤 | 全期 2,646／2,646 日 |
| 官方開高低收與兩份每日報表 | 各 208／2,646 日，較上批增加 21 日。2026 年截至 11/13 為 208／208 日 |
| 大盤缺口 | 只剩 2016–2025 年官方開高低收，共 2,438 日 |
| 個股 PIT 與公司行動品質 | 全市場歷史母體分母未定，2020–2022 年 247 個零行情代碼個別 PIT 通過 0 個。公司行動權益及行情例外待驗收，現有缺行情段落 642 段，其中 4 段已複核 |

以下三個檔案均從私人 Drive 讀回，位元組與上傳檔相符。ZIP 成員 SHA256 亦重算相符。

- [6 月原件 ZIP](https://drive.google.com/file/d/1L8mhVFZ-VSo2uMR_H8IMh-WGxLkZcziA/view?usp=drivesdk)，SHA256 `95b68acbec0ea88f43892662f07d212b79bd9d0c439ca385408521647275d1ec`
- [全期逐日驗收 v3 ZIP](https://drive.google.com/file/d/1ORoDxG8Xi4J5VZOc6DOZg1mlneJXKtEq/view?usp=drivesdk)，SHA256 `52bbcfe7e471d9d65e8c71df66eba395bb40379531f9f15b557fdf54a4786b21`
- [繁中純黑 PDF](https://drive.google.com/file/d/1JPThWFtfKVAiDQFfbG6nMUdkcGxdBOX7/view?usp=drivesdk)，SHA256 `c8fd767d127918ef5f8bafaa5390cfd4cc81d65c5a6d24e642155105b58bedf4`

以 #46233740768 的已校驗封存為資料底稿，與上一版逐日驗收比對。此次為離線資料更新，既有 3 項單元測試通過，FinMind 新資料請求 0 次。6 月原件另用價格原件封存名稱，避免既有雙原件匯入器把它當成含成交 CSV 的壓縮包。接續可讀取 v3 的 `june_daily_exact_reconciliation.csv`、`quality.json` 及 `input_manifest.json`，或用一併封存的 `replay_june.py` 配合本專案模組、已存在的月份封存與 v2 驗收檔重播。舊流程目前無需觸發。全期驗收維持 `REVIEW_REQUIRED`，策略分析及回測仍待全期通過及使用者批准。

## 2026/11/29 個股平行驗收與每小時交接

三路以已核對 SHA256 的個股來源 checkpoint、官方補證輸入包和大盤逐日驗收 v3 實跑。逐路輸出可續查的 CSV 與 progress.json。全期 8,704 份個股來源回覆收齊，三路品質仍待審。離線重播結果逐檔一致，既有 3 項單元測試通過，FinMind 新資料請求 0 次。本輪沒有新的 Actions Run。資料底稿承接 #46233740768。

| 路徑 | 首批處理與剩餘 |
|---|---|
| 歷史身分 PIT | 確認 247 個零行情代碼的來源回覆，84 碼有證交所日期事件，68 碼有研究期前終止上市線索，89 碼尚無可歸類線索。類別可重疊。歷史完整身分通過 0，全市場有效分母待定。 |
| 公司行動 | 1,278 筆股利決議整理成事件待辦，董事會日期 1,277 筆，股東會日期 551 筆。需補除權息生效、支付、減資、分割及實際權益，正式通過 0。 |
| 行情品質 | 逐段重算 642 段與 13,636 個代碼交易日，維持 4 段有日期線索。2,656 份來源回覆含 164,892 列待判價量或交易狀態，未見落在非交易日的列。 |
| 大盤 | 交易日與收盤 2,646／2,646，開高低收 208／2,646，剩 2016–2025 年 2,438 日。 |

- [私人逐路驗收 ZIP](https://drive.google.com/file/d/1vCEx4TVXDGXNBWiJBLe1n5O6cf5mKy8B/view?usp=drivesdk)，讀回 SHA256 `71ad6a0155b722a8066637c021bcc4973a8e8eabed073c492d39f72da5fa3ff0`，9 個封存成員雜湊均吻合。
- [繁中純黑 PDF](https://drive.google.com/file/d/1PgvE7p1Cz1nENm7Odr80iVl7aNkbKKQh/view?usp=drivesdk)，讀回 SHA256 `59186850009926af6e137357be55aff23b40af54cab247140b8b9050626ee6c1`。
- [股票重播程式](v13_parallel_stock_qa.py) 以 `python -m research_market_daily.v13_parallel_stock_qa` 執行，參數為 `--checkpoint`、`--evidence`、`--market-qa` 及全新 `--output` 路徑。預設三路平行，可加 `--track pit`、`--track corporate_actions` 或 `--track price_quality` 單路查驗。此版重播當前已釘選的輸入雜湊，以輸出為查核基線。新資料按來源、日期、可用性與 SHA 驗證後再追加入帳，無增量不重播同一包。
- [進度與跨輪錯誤紀錄](stock_qa_progress.json) 由原每小時 :30 監控讀取和續寫。每次只新增可查證的結果與嘗試。相同來源操作與根因跨輪累加兩次即停止並當輪回報，能由使用者解除的阻礙第一次即報。櫃買公告 DSP 原頁 11300110841、11300095221 均 HTTP 403，已停止該直接讀取路徑並通知。另一次櫃買公告儲存路徑也得到 HTTP 403，先停等其他來源。此為連線存取阻礙，無 GitHub Run ID。可續查已授權的 [政府開放資料 11543](https://data.gov.tw/dataset/11543)、[48665](https://data.gov.tw/dataset/48665) 和各交易所官方事件資料。原頁搜尋索引只是線索。
- 原監控的每小時 :30 排程保留。續做獨立三路，新結果回寫 Issue #181 和進度檔。無可靠全期完成時間。全期品質通過後等待使用者明確批准才啟動策略研究。
