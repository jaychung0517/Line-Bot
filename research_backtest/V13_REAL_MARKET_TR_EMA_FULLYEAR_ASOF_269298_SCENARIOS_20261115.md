# V1.3｜2026-11-15 真實大盤報酬指數 EMA × 全部269,298 A/B/C與EMA5/10結構R情境

**研究狀態 `EXPLORATORY_ONLY_NO_FORMAL_INVESTMENT_EDGE`。** 使用者確認所有來源訊號44,883條仍為研究主軸：T收盤實際紅K及至少昨量/前5MA/前60MA之2倍、T+1進場A開盤≤+1%／B開盤≤+3%／C含B並對>+3%跳空「前收盤高一檔」日K觸價之**未確認成交假設**。結構R0、日終確認次日生效EMA5/EMA10防守、條件時間停損、含往返估計交易成本；最多持股3/5/8/10、100%可用現金/可零股的組合比較始終是獨立研究線，不能取代全訊號資料。

## 這次真實取得／驗證的新資料

- [GitHub研究PR #134](https://github.com/jaychung0517/Line-Bot/pull/134) 已合併main `e748390690e00d76f3aea06bbf718a6dca2c9cd9`；CI #43661169709 **1060 passed / 1 skipped / 2 existing warnings**，只新增嚴格兩筆Free市場基準Index來源稽核、研究workflow與資料確認文件，正式掃描器/LINE/Kronos/Secret/券商/排程完全不動。
- [一次性新實際Index Action #43661250377](https://github.com/jaychung0517/Line-Bot/actions/runs/43661250377) **兩工作都成功**，只有FinMind Free `TaiwanStockTotalReturnIndex` data_id=TAIEX、TPEx，2025-09-01～2026-11-13 **各291筆實際觀測**，原始JSON/manifest SHA及下一獨立job CRC/SHA replay PASS；私人Drive既有備份檔ID `1iIbHciu6yPMh8cmz2AEnLveEh8vSRmko`，upload_verified，ZIP SHA256 `0721f48dd56f544c262d2245311eca6e523d8d2b06707fd1ac0540adfd81b1c9`。
- 新GitHub Artifact原始來源 ZIP SHA `869073498e0ef684ea97545e75368cdc8da77bb0d7c204deea31481e2fa51f95`；原已存2026-11-12 13表中2張歷史報酬指數原始ZIP SHA `89d06a9fd7faa880a5f439f037badb300413c306d075c77d4875829bb117ddf9`，TAIEX歷史5665筆2003～2025、TPEx歷史4919筆2006～2025；舊新來源**83個日期重疊，TWSE/TPEx兩市場所有點位逐一完全一致**，沒有補0、外插或亂接。
- **必須標記**：`TaiwanStockTotalReturnIndex`是含息**報酬指數**，不是一般交易軟體上的加權/櫃買**現貨價格指數**。允許作當時總報酬市場趨勢研究，任何正式價格大盤策略還須另取官方現貨價格Index，不可偷換。

## 269298個情境全部T日期對到相同市場EMA20/EMA60

已下載並SHA核對使用者owner-private [V1.3 269,298個A/B/C×EMA5/10情境來源](https://drive.google.com/file/d/1UJimoca_ji_VuOXR4zQOVQCEEc581gG1/view) SHA `48a86de815c11b5b44e7714d4151cde72021174d84a1b4f9207b2d3f404b8720`。每個訊號 **T收盤**觀察所屬TWSE/TPEx報酬指數，Tclose > EMA20 > EMA60=UP, Tclose < EMA20 < EMA60=DOWN, 其他=MIXED。指數至少用60個截至T的歷史交易日暖機；隔日T+1才開單，沒有用未來T+1大盤狀態決定T日訊號。

結果：**269,298／269,298** 情境都有T當日市場來源；其中**237,750** (88.3%)個情境的T後仍有至少30個該市場來源交易日可觀察，**31,548**情境位於最後30個來源交易日內，仍保留在全集，不混入「成熟30日」分組，勿當0R或假退出。四市場公司原始研究只有44,883筆獨立 T訊號，不能把269298叫做269298個獨立市場事件。

### 成熟30日子樣本， B開盤≤+3%＋個股EMA5範例

| 股票市場 | 所屬市場報酬指數T日排列 | T訊號數 | 完成模擬出場 | 已平倉者平均淨R | 訊號日期數 |
|---|---|---:|---:|---:|---:|
| TWSE | UP |19,225|14,529|−0.12209R|171|
| TWSE | MIXED |2,887|2,022|−0.16010R|41|
| TWSE | DOWN |**0**|**0**|未知|**0**|
| TPEx | UP |13,290|9,780|−0.10796R|145|
| TPEx | MIXED |3,730|2,558|−0.10833R|58|
| TPEx | DOWN |493|314|−0.07488R|**9**|

上市 DOWN 所有原信號都在最後30交易日，不能用包含右設限的全樣本虛假比較得出空頭必大跌；櫃買 DOWN 只有9個獨立訊號日，不可把314筆完成交易當314個互相獨立宏觀時點。三種狀態的均淨R在這個模型中都**沒有任何可靠正期望**。

### 12組A/B/C×EMA5/10的UP vs MIXED差異日期cluster不確定性

對成熟30日樣本，以T日日期整群bootstrap**1000次**估計平均淨R差（UP−MIXED）：
- TWSE B+EMA5：差+0.03801R，95%日期群聚區間 **[−0.08011,+0.14678]R**，UP171日、MIXED41日；
- TPEx B+EMA5：差+0.000373R，區間 **[−0.10255,+0.10686]R**，UP145日、MIXED58日。
- **12／12組的95%差異區間都包含0**；不支持把「大盤多頭總報酬EMA排列」立刻升級為正式降低風險或提高E[R]的選股篩選。這不是因果實驗、沒有真正2020～22跨年度獨立驗證，且非spot價格Index，具有存活者與公司權益的未決偏差。

## PDF、來源SHA與嚴格私人重現資料

- 3頁繁中 [V1.3 大盤總報酬 EMA 與結構R研究PDF](https://drive.google.com/file/d/1MLRt_eLVlDlXcxdE7jBrwvVkqmOOBg-S/view) 存使用者 [專屬V1.3 PDF報告資料夾](https://drive.google.com/drive/folders/1CWsjXT1JsKwjQNw_J-KUIwpN80u6bnGn)，126,941 bytes SHA `f02a08276dce575afe70bb6fa470f5a207372a56fde2f623add4718c798a795f`，已從Google Drive重新下載 SHA逐byte一致、PDF3頁內容完全相同，已PDF渲染人工檢查；
- 完整私有衍生 [可重播報告ZIP](https://drive.google.com/file/d/1F_DRyuTvEZVRkrsyrdrVbeiZVgGRmsIO/view) 144,594bytes SHA `e6bb240f2b9b09e2940000ed0f9946061025d112099b673d12eef29bf4f25e2d`，已上傳後重新下載全檔SHA一致、ZIP CRC與13件成員SHA PASS。內含可重放 **四份來源SHA驗收和大盤分組/尾端成熟度/日期群聚bootstrap Python**、66格全/成熟市場組、12政策差異、個股EMA5/10配對聚合、報告及來源證據。**不包含FinMind原始全部股價及個別269,298筆私有交易記錄**，三個原始研究來源ZIP仍分別存取其既有私人授權檔。

## 下一輪優先及原限制

1. 本次首次從現存公司廣度 proxy 進入**真正有日期來源的兩市場報酬指數**研究；下一步取得正規TWSE/TPEx**現貨價格指數**合法歷史區間，與報酬指數分開對照，控制上市/上櫃公司、樣本年度及不同指數口徑。接著按正式大盤EMA狀態/ATR/變動速度 × 全部可量化T前型態 × 爆量倍率（2/3/4/5/6/8/10）分組分析，先預註冊閾值防止事後挑選。
2. 等既有獨立2020～2022 FinMind Free歷史下載完成（最新確認1710/2176，餘466），跨年度測獨立2019/2020後表現；勿重抓2023～26已完整個股價量。不需停下全部研究等待每條歷史PIT完全補完，仍需標明限制。
3. 繼續追蹤先前[283條未確認出場的組合情境記錄](https://drive.google.com/drive/folders/1V7MwGJ6jmQcIF0DeMu1wG6gzMml83Qt7)，只有新正確行情/公司行動才能更新，不能把觀察窗右設限當已平倉，且零股與100%資金正式假設保留。不改正式 `pattern_scanner_stage1_integrated.py`、`stock_scanner_integrated.yml`、LINE、Kronos、Secrets、券商或原有hourly/twohour工作排程。
