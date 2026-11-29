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
