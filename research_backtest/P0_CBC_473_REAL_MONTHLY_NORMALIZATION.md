# P0：央行官方真實 473 個月原始來源已取得——歷史市場月頻數據入庫規格

## 已獲實際官方資料、不是模擬
- [政府資料集 #10804](https://data.gov.tw/dataset/10804)「股票市場統計—股票交易與股價指數」，註明 **1987 年 5 月起月資料**、OGD v1。
- [中央銀行統計資料庫開放授權宣告](https://cpx.cbc.gov.tw/Tree/PublicStatement)，著作權範圍為政府資料開放授權條款第1版、須註明資料來源。
- [央行官方 API 文件](https://cpx.cbc.gov.tw/Data/ExportToAPIInfo)，功能代號 `EG27M01`、固定 URL `https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=EG27M01`。
- 2026-11-13 原始 [on-main 來源 run #43394475232](https://github.com/jaychung0517/Line-Bot/actions/runs/43394475232) 已透過**唯一一個**官方 HTTPS GET 取得 **56,925 bytes** 的真實 CBC 官方原始 JSON，SHA256 `918340861909baa2083effbe19691c69ed30f6f27b50a34995efe9f2cf15405f`。第一次解碼器依官方文件概念性 Header/DataSet/Structure 欄位名稱檢查，發現原始 JSON 的真實欄名不同而標記 `SOURCE_SCHEMA_UNVERIFIED`；來源原始位元組未遺失或修改。
- GitHub owner-private 原始 artifact **#14021239742**、ZIP 23,575 bytes SHA256 `b28b823807eabacfa5658ad8999676e49cdbb3ac3162c9465415c345086eed0f`，兩個獨立工作來源 SHA 驗證成功。完整原始 ZIP 已封存在 owner-private Google Drive `TW_Stock_Volume_Backtest`：https://drive.google.com/file/d/1Zajtm6kcR2ykfi6GxK_1KXL3NKs5wa9_/view，**重下載 ZIP 的全部 bytes、SHA 和 CRC 皆完全一致**。

## 這次建立的真實原始 JSON 對應表（不是猜欄位）

實際 JSON 的 JSON path 是：
- `$.meta`，含 `sender="中央銀行"`、`filename="EG27M01.px"`、`matrix="EG27"`、`last_updated="2026-10-28"`、原始來源與單位資訊；
- `$.data.dataSets`，真實觀察 **473** 列，每列 **13** 欄（1 個 `YYYYMMM` 月代號＋六個原始統計值／六個同比年增率），順序為 `1987M05` 起、至 `2026M09`，連續未缺月份；
- `$.data.structure.Table1` 是六種上市整體統計指標：上市公司家數、上市股票總面額、上市股票總市值、上市股票總成交值、上市股票日平均成交值、**加權平均股價指數**；
- `$.data.structure.Table2` 是兩種原始值／年增率。來源缺漏 `"-"` 一律保留為 NULL/空字串，不得轉成 0；同比年增率可以是負數。原始金額的單位由 CBC 原始 metadata 定義，僅作資料欄位標示。
- 將完整已 SHA 凍結的舊私人 ZIP **離線解碼**成 `cbc_eg27m01_1987_2026_monthly_market_aggregate.csv`，473 列，含 period/source SHA 和十二個原始/同比欄位，附上來源版本／資料缺值統計與 `STOP_REVIEW_REQUIRED` quality gate。工作流程第二個 job 無市場 API 存取，重新取第一階段歷史原始私有 ZIP 並完全 byte-for-byte 復算 CSV、manifest 和品質 gate。

**意義和未通過事項**：這批資料確實補齊了**臺灣上市整體月頻市場統計自 1987/05 到 2026/09**，對日後市場長期結構和取樣偏差 QA 有價值，但不包含任何一檔個股的 500 根有效**日 K**；不包含上櫃個股日行情、歷史下市／櫃轉市 PIT 普通股證券名單、原始公司行動（現金股利、股票股利、減資、合併、公告／除權／給付時間），不能單靠這些月資料計算 T−1／T 日／EMA21 或當日是否可交易。CBC 月統計的 2026 年最新 revised 版本不可直接當成每個 1987–2026 歷史月內當時已公開資料；無公告 known_at 資料者必須獨立管理公佈時點。不能宣稱 2006–2026 個股全市場完整歷史或 R 倍數可執行波段 PnL。

**下一個資料 P0 主路徑仍是官方歷史逐日檔**：證交所 A05「每日收盤行情」標示 2003-12-01 起、內部用 NT$1,000/月；櫃買中心 STKT1/2 個股日行情標示 2015-11-16 起、內部用 NT$1,000/月，早期 OTC 2006–2015 需另找；簽訂／付費之前必須書面確認指定月份回補總成本、保存於私人 Drive/Supabase/研究 GitHub 的權利、完整下市櫃股票、歷史公司行動、交易日與舊版 schema。未經使用者同意不付款、不大量爬取疑義網站。

繼續沿用 Google Drive 原始《台股全市場爆量前型態與短線交易大型回測｜研究規格 V1.2》：目標為 2006–2026 或合法可得的最長全個股日資料、500 根有效日 K 暖機、歷史原始企業行動，後續才研發新的 T−1 型態與市場/EMA20/21/23 交互作用、初始結構風險 R、第三持有日未推進才退出以及上漲波段延伸/追蹤出場。本次沒有修改正式選股程式、LINE、Kronos 或原有監控、排程和任何交易帳戶。
