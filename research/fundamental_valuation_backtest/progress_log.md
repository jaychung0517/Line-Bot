# 進度紀錄：基本面估值 × 條件式出場回測 V1.0

---

## 2026-12-07 12:50（台灣時間）— 步驟 1、2 完成；步驟 3 全市場抓取已啟動

### 與使用者討論後確定的修訂（相對 HANDOFF.md）

| # | 項目 | 交接檔原文 | 修訂 | 理由 |
|---|---|---|---|---|
| R1 | 存放位置 | — | 同一 repo、獨立目錄；原始資料不進 git（存 Actions cache，精簡面板走 artifact） | 沿用既有 FinMind／官方公司行動／Drive 流程 |
| R2 | token 環境變數 | `FINMIND_TOKEN` | 沿用既有 Secret `FINMIND_API_TOKEN`（程式也接受 `FINMIND_TOKEN`） | 不另設 Secret |
| R3 | 歷史本益比 | FinMind TaiwanStockPER | **自算**：每個歷史日期以當時可用資料算出與預估 EPS 同定義的 EPS，再算股價 ÷ EPS 的百分位 | 消除落後／前瞻 EPS 混用；時點完全可控；省約 2,300 次請求。FinMind 本益比只抽 5 檔核對 |
| R4 | 財報可使用日 | 5/16、8/15、11/15、次年 4/1 | 2013 起（IFRS）維持；**2012 年（含）以前**改為 5/1、9/1、11/1、次年 5/1 | 舊制季報 1 個月、半年報 2 個月；年報 99 年版為 3 個月，更早版本未確認，保守取 5/1 |
| R5 | 財報重編 | 記錄為已知限制 | 加做：①季營收 vs 同季 3 個月月營收對帳，量化重編／重分類；②所有財報再延後 30 天的敏感度測試 | FinMind 只有最新版本（`create_time` 為空） |
| R6 | 股數來源 | 資產負債表股本 ÷ 面額 | `TaiwanStockShareholding.NumberOfSharesIssued`（每日已發行股數） | 資產負債表 2012 年起才有資料；已發行股數直接處理面額非 10 元 |
| R7 | 還原股價 | TaiwanStockPriceAdj | 原始股價＋官方除權息／減資結果表自行還原（沿用 `research_v2/corporate_actions.py` 的方法） | 還原股價需贊助方案 |
| R8 | 月營收來源 | — | 只用 FinMind，不用 XQ 匯出 | XQ 也沒有歷史版本、無法自動重跑、下市股不全 |

### 步驟 1：FinMind 資料集確認（2026-12-07 實測）

| 資料集 | 免費 | 一次請求涵蓋 | 備註 |
|---|---|---|---|
| TaiwanStockInfo | ✅ | 全部 | 4,406 列；含 twse／tpex／emerging，同一股票可能多列 |
| TaiwanStockDelisting | ✅ | 全部 | 729 列（含 ETF）；2010 年後下市的 4 位數代號約 330 檔；**無產業別** |
| TaiwanStockPrice | ✅ | 2005 起整段 | 欄位 open/max/min/close/Trading_Volume/Trading_money |
| TaiwanStockPriceAdj | ❌ 需贊助 | — | 改用 R7 |
| TaiwanStockMonthRevenue | ✅ | 2005 起整段 | `create_time` 空白 → 無歷史版本 |
| TaiwanStockFinancialStatements | ✅ | 2005 起整段 | **第 4 季已是單季**（2330 2025Q4 = 10,460.9 億，與 10–12 月月營收合計一致） |
| TaiwanStockBalanceSheet | ✅ | **2012 起** | 不採用，改 R6 |
| TaiwanStockShareholding | ✅ | 2005 起整段 | `NumberOfSharesIssued` |
| TaiwanStockPER | ✅ | 2005-09 起 | 只做核對（R3） |
| TaiwanStockInstitutionalInvestorsBuySell | ✅ | **2012-05 起** | F1 外資條件無法檢驗 2010–2012-04，階段 2 要註明 |
| TaiwanStockDividend／DividendResult | ✅ | 整段 | 0050 含息基準用 |
| TaiwanStockTotalReturnIndex | ✅ | 2005 起 | data_id = TAIEX（加權報酬指數）、TPEx（櫃買報酬指數） |
| TaiwanStockCapitalReductionReferencePrice | ❌ 需贊助 | — | 改用官方 TWTAUU／revivt |
| TaiwanStockParValueChange／SplitPrice | ✅ | 全部 | 2019 年起才有事件 |

官方來源（低頻率，每次間隔 6 秒）：
- TWSE 除權息 TWT49U：2005 起可查；TPEx 除權息 exDailyQ：約 2007／2008 起
- TWSE 減資 TWTAUU：**2011 起**才可查；TPEx 減資 revivt：約 2013／2014 起才有資料
  → 2010 年（上市）與 2010–2013 年（上櫃）的減資事件缺官方資料，之後以「股價跳空超過漲跌幅＋已發行股數減少」推定並標記
- 公司基本資料：TWSE OpenAPI t187ap03_L（mopsfin CSV 從雲端 IP 被擋）、TPEx mopsfin t187ap03_O.csv
- 額度：登入會員 600 次／小時（程式上限 570）；匿名 300（程式上限 270）

### 步驟 2：目錄、config、快取抓取層、10 檔試抓 — 完成

- `config.yaml`：全部參數（含 R4 依年代的可使用日）
- `src/fetch.py`：快取（同資料集＋代號＋區間只抓一次，含「免費不提供／查無資料」也記錄）、滾動 3600 秒速率限制（持久化）、
  402／429 立即停止、5xx 重試退避、manifest（原始回應與 parquet 的 SHA-256）；token 只放在 HTTP header
- `src/pack.py`：合併成分析用精簡面板（股數只存變動日）
- `tests/test_fetch.py`：7 項通過（分類、速率限制、代號過濾、快取不重抓、token 不落地）
- 10 檔試抓（2330、2317、2454、3008、2308、1101、2603、6505、3034、2412）：匿名額度 55 次請求，40 個檔案全部成功
- 欄位驗證：
  - 歸屬母公司淨利：IFRS 期間用 `EquityAttributableToOwnersOfParent`（淨利（淨損）歸屬於母公司業主）；2012 年（含）以前只有 `NetIncome`
  - 毛利 `GrossProfit`、營收 `Revenue`、`EPS` 兩個年代都有（origin_name 文字不同）
  - 季營收 vs 同季月營收合計：IFRS 期間 550 季中位數差 0%、最大 3.8%；2012 年以前 320 季中位數差 0%，但 2005–2006 有少數差 10–43%（1101、3008、2317）→ 資料品質報告要列出
- 每檔原始資料約 0.3 MB（股價約 110 KB 最大），全市場約 500 MB → 不放 artifact，放 Actions cache

### 步驟 3：全市場抓取 — 進行中

- `.github/workflows/fvb_fetch.yml`：push 到本分支即觸發；4 段 job 依序執行（每段最多約 5.4 小時），之後打包精簡面板上傳 artifact `fvb-panel`（保留 5 天）
- 要抓：約 2,250 檔（現存上市櫃普通股，排除已知金融保險，加上 2010 年後下市者）× 4 資料集 ≈ 9,000 次 → 約 16–17 小時
- 下市股沒有產業別，先全抓，金融股在 universe.py 依科目結構（無毛利）與代號再排除

### 下一步
1. 抓取期間：用 10 檔試抓資料實作 `pit.py`、`features.py` 與時點單元測試（步驟 4）
2. 抓完後：下載 `fvb-panel`，產出資料品質報告（缺值、異常值、公布日分布、季／月營收對帳、減資推定事件）

### 已知問題
- 興櫃期間的股價：FinMind 股價包含上市櫃前的興櫃交易。官方上市／上櫃日期只有「現存公司」的資料（上櫃轉上市者只有上市日），
  下市股沒有。universe.py 要決定上市櫃起始日的判斷方式，並量化受影響檔數
- 代號重複使用：173 個下市代號也出現在現存清單（可能是轉板或代號被重新使用），universe.py 要處理
- 舊制年報期限（99 年 6 月修正前）未查證；目前以保守的次年 5/1 處理
