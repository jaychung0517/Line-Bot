# P0｜原始股利分派決議資料與真實除權息／付款權益不可混淆

依據 Google Drive 使用者原始《台股全市場爆量前型態與短線交易大型回測｜研究規格 V1.2》：目標合法且可長期封存的 2006–2026／最長可得全 TWSE+TPEx 上市上櫃包含已下市櫃、500 根原始有效日 K 暖機、歷史 issuer-day PIT、原始公司行動宣布／除權／給付和實際可交易 R 動態波段出場；**目前只補充公司行動來源，非新回測**。

## 專屬明確開放授權的原始文件

1. [政府 OGD 原始資料集 #31612「上市公司股利分派情形」](https://data.gov.tw/dataset/31612) 標示明確採用「政府資料開放授權條款－第 1 版」、每日更新、免費。
2. [TWSE 官方 OpenAPI OAS](https://openapi.twse.com.tw/) `GET /opendata/t187ap45_L`，定點 URI `https://openapi.twse.com.tw/v1/opendata/t187ap45_L`。來源原始 JSON 中包含出表日期、公司代碼（包括非普通股特殊類別）、董事會（擬議）股利分派日、股東會日期、決議／擬議進度、股利年度與股利所屬季別及期間、現金／股票發放類型和數額。
3. 只執行一次確定 OGD 授權的官方 HTTPS GET，25 秒與 16 MiB 上限，403/429/連線不可用就留存失敗，不更換 URL、繞過限制或重試大量爬取。保留原始檔、來源 URL、明確 OGD 授權、來源 UTC 取得時間、原始 SHA256、取得時內容與完整非改寫 JSON（原始章程與備註亦不刪除）。
4. 衍生 `ogd31612_issuer_dividend_decisions_expost.csv` 精確 Decimal 欄位：盈餘現金股利、法定公積現金股利、資本公積現金股利、盈餘轉增資股票分配、法定／資本公積配股、股東配股總股數。原始股利年度民國／西元年轉換，董事會、股東會、出表日期精確轉 ISO；原始公司代碼不當成 PIT ordinary security ID。同個代號不同季別／決議階段全保留，**不依今日狀態刪除**。
5. 不將 `0.000000`、空白與缺值混成一種，負數或非數字依品質驗證 fail closed。每筆 source row 有原始來源 SHA。第二個 GitHub job 從私人 Artifact 下載先前原始資料，獨立重新計算 event table 內容 SHA，無第 2 次行情 API GET。所有檔案只存在 owner-private GitHub Artifact / Google Drive。

## 後續 PIT 權益必要資料仍然缺失

- **分派提案／董事會決議日不是實際除息日、除權日、權益登記基準日、股利支付日、股票發放日**，不能用歷史決議的現金數額直接加在當日股價上計算投資人實現淨 R 或當時已公開訊息。
- 原始 JSON `出表日期` 是**取得時資料集中的事後快照出表日**，不證明當時歷史某股的股利案以同內容／同提案階段已公告可見；董事會「擬議」可能之後修正，當時可得性、正式公告時刻和 PIT revisions **NOT_VERIFIED**。
- OGD #89748 `https://data.gov.tw/dataset/89748` / TWSE `/exchangeReport/TWT48U_ALL` 是**上市除權息預告**；OGD #11633 `https://data.gov.tw/dataset/11633` 是**上櫃除權息計算結果**、OGD #11634 是**上櫃除權息預告**。這是未來要單獨調查的其他**獨立資料集專屬授權**，沒有因 #31612 而自動完成全時期原始股利／配股帳務。
- 官方 V1.2 實際動態持有 R 實現淨損益需要 ex-date、資格持股／record-date、payment-date、股數變動與權利分配、現金股利稅務、認購權、減資退款、合併配股以及實際 T+1 可成交狀態。除權息資料的現在快照不代表 2006–2026 歷史完整 archive。這個來源可能只提供較近股利年度，須待原始取得後才知道其實際年度分布。
- **不以股利案資料代替歷史普通股母體、下市櫃、上市起始及每股歷史日 K 資料**。原已取得 TWSE 官方 #11543 2001–2026 共 265 筆歷史終止上市事件；上櫃網站互動查詢的下櫃紀錄是否可長期全量封存授權尚未確認，不自行批次重爬。
- P0 `STOP_REVIEW_REQUIRED` 在含上櫃公司完整起始／下櫃身分、2006–2026 或最長授權可得 500-bar 日 OHLCV、每期 full corporate cash/share accounting、歷史 trading days 與 late-release PIT 措施驗證前不解除。

本 PR 限四項研究檔案，完全不改 `pattern_scanner_stage1_integrated.py`、`.github/workflows/stock_scanner_integrated.yml`、LINE、Kronos、Fugle/FinMind GH secrets、交易或其他定時 P0 快照與每小時監控／兩小時回報。歷史商業資料購買須另由使用者明確授權。
