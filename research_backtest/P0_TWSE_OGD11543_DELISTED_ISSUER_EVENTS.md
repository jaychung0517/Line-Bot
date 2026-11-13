# P0｜官方 TWSE 歷史終止上市事件表（OGD 資料集 11543）

**來源法定範圍與證據**
- [政府資料開放平臺「終止上市公司」#11543](https://data.gov.tw/dataset/11543)，官方提供機關金融監督管理委員會證券期貨局（證交所資料），標示**政府資料開放授權條款第 1 版**，免費、不定期更新，欄位「終止上市日期、公司名稱、上市編號」。這個具體 OGD 授權不擴張到證交所整站未標示的歷史個股行情、付費 A05 或其他第三方行情。
- [證交所官方 OAS 項目](https://openapi.twse.com.tw/) `GET /company/suspendListingCsvAndHtml`，本階段只下載一次精確指定的 `https://openapi.twse.com.tw/v1/company/suspendListingCsvAndHtml` 原始 JSON（`Code, Company, DelistingDate`）。不能跨 URL 分頁、暴力掃描過去年份、使用無授權登入或繞過 HTTP 403/429。
- GitHub 獨立 research workflow 由 on-main push 自動啟動一次，之後手動 dispatch 才重跑；無 cron，也不使用 Fugle/FinMind、證券商帳戶、任何個人 API key。原始官方 JSON bytes 加來源 URL、政府 OGD 授權、UTC 取得時間、完整原始 SHA256、數量及交易所提供的民國年月日；逐筆轉換 ISO 日期。只接受來源中同時有超過 100 筆、含 2008 年前及 2024 年後的紀錄，避免誤把最新頁面當全歷史；其餘來源結構異動將留存原始資料但標記 NOT_ADMITTED。
- 衍生 `twse_expost_delisting_events.csv` 按原始日期、代碼排序：`venue, source_code, source_company_name, reported_termination_date, original_source_sha256`，另有固定 `historical_ordinary_share_verified=False`、`original_known_at_for_historic_signal=False`、`issuer_identity_code_reuse_reconciled=False`。**這三個欄位不得因原始來源可讀就改成 True。** 只保留原始 source code（含 6 位 TDR），絕不把四位代碼全部視為普通股或以終止日強行推斷歷史 issuer 身分。
- 來源不包含上市起始日、櫃轉市、首次有效交易日、下市前停止交易/停牌、合併換股或後來重用代碼的歷史 issuer ID，亦不包含任何曾下市個股的原始歷史日 K 或現金/股票股利、減資對帳。來源中可能含 TDR、創新板與其他非一般普通股，必須和真實歷史證券類型、上市日期/櫃買資料交叉驗證。這是**事後證券終止事件**，絕不可當作 T−1 已知的選股特徵或預先預測下市。
- 這個來源僅是 TWSE，不含 TPEx 下櫃；不以這一張表宣稱全市場普通股歷史母體完整，不因下市紀錄本身就將公司過往全部交易日補上，也不能認定其某天收盤與出場可實現。
- GitHub Action job1 驗證完整研究回歸，再真實下載官方 OGD 原始 JSON 及衍生日期事件 CSV、來源數量/年份與 SHA；job2 只從私人 Artifact 取回第一個工作封存的原始資料，獨立重算全部 SHA、列數、文件與 source event CSV；不發第二次市場 API GET。原始與資料處理紀錄永不進 public repository，14 天 GitHub Artifact 不是永久備份，通過檢核後上傳使用者既有私有 Google Drive `TW_Stock_Volume_Backtest` 並重新下載驗證。

**研究 V1.2 的 P0 未完成清單**
- 2006–2026 台股上市與上櫃普通股（含已終止上市櫃及轉板）每日源 OHLCV＋交易日曆；每次事件前 500 根有效原始日 K；
- 完整 TWSE/TPEx 歷史時點有效證券身分、法定公司識別碼、撤銷上市/轉板/重新使用代號鏈結；
- 原始企業行動：公告日/除權日/基準日/股利交付、減資、換股、合併；停牌／處置情況；歷史大盤/產業每日行情；
- 可執行的 R 初始結構風險及動態波段停損、三日不推進才出場等研究要在資料完成後驗證。

使用者尚未同意任何證交所／櫃買中心付費歷史資料採購，不得購買、不得擅自批次抓取交易所網站未單獨授權的歷史行情。本 PR 不修改正式選股掃描器、LINE、Kronos、Secrets 或原有每日 P0/每小時監控/兩小時報告排程。
