# 台股掃描整合版（重新整合，非 Deep Research 原 8 個檔案）

## 台股大型回測 V1.3｜主線與副線研究交接（2026-11-30）

> 本節是接手入口，不是即時監控數字。資料狀態基準：台灣時間 2026-11-30 10:30 排程查核（實際 10:27:03–10:27:30）。新進度以實際 Actions、Git commit、Issue #181、私人 Drive 原件及雜湊為準。原有掃描器部署說明保留於下方。

### 1. 研究入口及不可更動範圍

- 專案：私人 `jaychung0517/Line-Bot`；正式程式在 main，資料補證分支為 `research/v13-dated-official-evidence`。
- [主線交接 Issue #181](https://github.com/jaychung0517/Line-Bot/issues/181)；[資料品質驗收 README](https://github.com/jaychung0517/Line-Bot/blob/research/v13-dated-official-evidence/research_market_daily/README.md)；[最新 QA JSON](https://github.com/jaychung0517/Line-Bot/blob/research/v13-dated-official-evidence/research_market_daily/stock_qa_progress.json)；[歷史官方原件下載清單](https://github.com/jaychung0517/Line-Bot/blob/research/v13-dated-official-evidence/research_market_daily/official_history_downloads.md)。
- [四路持續驗收 Actions](https://github.com/jaychung0517/Line-Bot/actions/workflows/v13_continuous_data_qa.yml)；[大盤恢復與全期驗收 Actions](https://github.com/jaychung0517/Line-Bot/actions/workflows/v13_market_daily_recovery.yml)；[副線訓練 README](training_app/README.md)。
- 本研究與正式 `pattern_scanner_stage1_integrated.py`、`stock_scanner_integrated.yml`、LINE、Kronos、既有每日資料同步及訓練進度隔離。未經批准不改正式掃描器、不調整交易、不覆蓋原始封存、不修改 Secrets 或正式排程。
- 原始研究規格為使用者私人 Google Drive《台股全市場爆量前型態與短線交易大型回測｜研究規格 V1.2》，另有 V1.3 研究紀錄及歷史官方補證 PDF。遇規則衝突先回讀原規格及最新明確指示。本節不取代原規格。

### 2. 主線研究：找出長期穩健的爆量前型態組合

研究期間 2016-01-01～2026-11-15（最後交易日 11/13），目標是完整的當時上市櫃普通股母體（包含後來下市、轉板、代碼沿用的股票），不是只回測現行上市公司。先有 1 年、3 年、5 年探索，再延伸全期。正式全期回測尚未開始。

- 爆量：盤後實際成交量／盤中研究另以當時可得預估量，對前一日成交量、前 5 日均量、前 60 日均量任一達 2 倍以上；當日紅 K（收盤高於開盤）。日線研究不以事後完整成交量模擬盤中已知訊號。分母不可含訊號日；不同倍率可獨立比較。
- 核心型態：低檔爆量、破底翻（Spring）、FVG、20 日新高、歷史新高、突破動能、支撐壓力互換（突破後回測不破）。事前型態以訊號前已知資料建構，訊號當日條件分開標記。
- 組合維度：爆量倍率與基準 × 事前型態 × 個股股價位階／EMA20、21、23 × 一般加權價格指數 EMA 位置、斜率、乖離 × 當時產業／題材；不得把今天的產業或熱門題材倒填歷史。新聞主題索引見 `research_backtest/data/v13_news_hot_industry_2016_2026_evidence.csv` 與 `research_backtest/v13_news_hot_theme_asof.py`，須有當時公司成員證據才可組合。
- 進出場：保留既有 E0～E4 及其變體，評估次日可成交進場、三日內無明顯變化的資金效率、EMA5/10 追蹤、前波高點等可量化出場；E3 依既有規格分批 25%／25%／50%，第一目標成交後剩餘部位停損提升至含成本保本價。完整成交規則以版本化程式及研究規格為準。
- 型態和成交量使用原始 K；實際報酬、停損、股數與權益應有一致的公司行動處理、原始成交價與現金／股數帳。不可把除息、分割或減資當成真實策略虧損，也不能在停牌、無成交或漲跌停不可成交時假設成交。
- 績效以扣交易成本淨報酬率 %、新台幣淨損益、30 萬現金組合報酬與最大回撤為主；固定投入本金含費用，未使用現金留帳，不以固定風險金額反推股數。R 只做風險診斷／圖庫探索標籤，不作策略排名，不能把 R 當成 %。比較逐年、樣本量、同日配對、刪除最大 5%／10% 贏家、真正未看過的樣本外、成本和資金限制。
- 已有成果但不能當正式結論：11/21 的 73 條條件 × 11 出場（803 比較），及 324 項敏感度研究屬 POSTHOC 探索；刪除前 10% 贏家後沒有穩健通過者。保留候選 14/15 的 E1/EMA5 作待驗觀察組，不宣稱找到長期穩健獲利策略。[探索報告與可重現附件](https://github.com/jaychung0517/Line-Bot/issues/181#issuecomment-7059093947)。
- **正式門檻：`full_period_gate = REVIEW_REQUIRED`。** 全期資料品質驗收通過並取得使用者明確批准後，才啟動正式組合回測；不可自行降低門檻、默認缺漏或重跑已完成的探索。

### 3. 副線研究：K 線辨識及互動訓練

目標是大量盲看爆量前型態、揭露爆量後實際走勢，培養辨識能力，發現值得量化的共同特徵，再回饋主線驗證。副線圖形學習不等於證明策略獲利。

- 四階段：第一階段成功組；第二階段失敗組；第三階段混合訓練（買入／不買）；第四階段獨立匿名實戰驗收。案例含成功、失敗、普通、邊界、洗盤後上漲及看似成功卻失敗。目標每日 200 題，先成功圖、再加入 1～2R 邊界與失敗案例；後續開放仍由使用者確認。
- 現有系統：`training_app/`（私人 Streamlit，自適應桌機、iPad、iPhone）；Google Drive 永久封存圖片／manifest，Apps Script 驗 SHA 後同步 Supabase Private Storage；PostgreSQL 保存跨裝置訓練進度。原首批 16 案例（8 成功＋8 失敗）只供介面與探索，4 題保留驗收不具統計證明力。
- 11/18：497 個成功候選（舊八模式淨 R 中位數 ≥2R）中 460 通過原始日 K 與觀察窗 QA，386 符合額外風險條件；實際新增製作 320 題／640 PNG，另保留成功驗收 20 題。加舊成功訓練 6 題，**同步成功後**預計共 326 題。此處未重新查證新 320 題的 Supabase 實際上線數，不應把 497 或 326 當成已上線。[320 題 QA 與同步手冊](training_app/STAGE1_SUCCESS_320_README_ZH.md)。
- 11/30 新的接手建議（待落實）：主線全市場 QA 與副線個案 QA 分離。可在現有 489 萬列原始行情上優先試掃最近一年、再擴 3 年、5 年、全期；不必等待不相干個股或歷史年份補證。**先逐案驗收再繪圖**；本次 README 更新尚未啟動新掃描、生成或上傳題庫。
- 個案最小門檻：股票在該段確為相同普通股身分；原件 SHA、日期順序、交易日曆、無重複、價量規則有效，排除未解釋零價、異常 OHLC、缺列、停復牌及公司行動失真。不能僅因未見旗標就視為公司行動已證實無事件；必要時逐窗查同期官方公告／行情。盲看截止 T 收盤，沿用既有 T−80 至 T+40 日 K 觀察窗及必要 EMA 暖機，至少含完整 60 日量基準；不得跨缺列拼接或人工補價。無法確認的窗格列入待審，不當成功或失敗。
- 圖形與標籤：先算可客觀重現的後續漲幅、回撤、上漲持續時間及達目標天數，明確定義以訊號收盤或次日可成交價為基準；單純走勢標籤不假裝為扣成本交易績效。若使用成功門檻或固定出場政策，先凍結規則並標記版本；正式淨報酬 %／固定本金損益待可成交成本模型驗證，不由 R 換算。
- 盲看不可含股票代碼、實際日期、事後報酬、未來價格範圍或未來分類線索；複盤才揭露。去重同股同日及近似訊號（既有 20 交易日隔離），保持訓練和保留集股票／時間窗隔離。紀錄每批母體、入選、排除原因、分類、圖檔 SHA、資料版本、已發布狀態。保留失敗／普通樣本防止只看成功造成偏差；圖庫不代表全市場勝率。
- 副線建議先做小批個案驗收及統計可用窗數，經確認再擴大量生產。新副線的個案門檻不等於放寬主線正式門檻；涉及既有發布設定仍需遵守使用者批准。

#### 3.1 「我的最愛」：主觀辨識特徵研究與選股規則開發（2026-11-26 設計）

**這不是一般書籤，而是副線連接主線及未來正式選股程式的重要研究入口。** 使用者在大量成功案例盲看訓練中，將自己一眼就能辨認、容易在實際選股時找到的爆量前型態收藏，建立個人最容易辨認的成功型態子圖庫，獨立複習並研究共同性，最終希望將可量化的共同特徵轉成快速掃描條件。收藏只表示使用者容易辨識，不代表已證明交易優勢。

**已實作功能（PR #188 及後續自訂標籤更新）：**

- 只開放第一階段已發布成功案例（`split=TRAIN`、`case_class=success`）。不收藏失敗、普通、進階混合或保留驗收案例；不擅自擴大此範圍。只能在本輪盲看、未揭露複盤時新增收藏及保存辨識特徵，避免看見事後走勢才挑選案例。
- 盲看時按「☆ 加入我的最愛」，可在盲看狀態移除；展開「我的辨識特徵」複選標籤。內建：低檔橫盤整理、低點逐步墊高、均線收斂、沿均線緩升、量縮整理、回測支撐、突破壓力、破底翻、其他容易辨識特徵。
- 可自行填寫 180 字內「我容易辨識的原因」，如「量縮三週後突破前高」。保存後，原因原文留在備註，正規化後成為本題標籤及同一學員可重用的標籤選項，不用重複輸入；每案例最多 24 個標籤。舊備註可轉為選項；大小寫與重複空白去重。若移除所有含某自訂標籤的收藏，該標籤會從選項消失，目前沒有獨立永久標籤字典。
- 成功組「學習檢視 → 我的最愛」獨立查看收藏盲看／複盤圖、單標籤次數及兩兩標籤共現組合、匯出匿名 CSV。收藏複習與匯出不計入正常訓練輪次完成數；重開隨機 200 題輪次不清除收藏。三項以上組合統計屬後續擴充，尚未實作。
- 保存於 Supabase PostgreSQL `public.training_favorites`，主鍵 `reviewer + dataset_sha + chart_id`，欄位 `tags_json`、`note`、`marked_utc`。使用同一學員代號在桌機、iPad、iPhone 讀取同一資料；不改 practice_views、training_rounds、training_round_items、decisions，不把收藏混進獨立驗收集。表啟用 RLS，撤銷 PUBLIC/anon/authenticated 權限，僅私人後端授權角色可用。
- 匿名 CSV 欄位為 `dataset_sha,chart_id,blind_pattern_tags,blind_note,marked_utc`，不包含股票代碼、訊號日期、事後 R、績效、私人圖片 URL 或 API 密鑰；後續研究以獲授權的私人 manifest 對應原始事件（保留 exchange、stock_code、T_signal_date、signal_definition_version、episode_id 及來源 SHA）。不得從匿名 CSV 猜測個股或公開私有資料。

**後續研究方向（尚未完成，不是現行掃描器功能）：**

1. 先累積日常盲看收藏及多標籤原因，以「自己容易辨認」為核心，不設定任意的最低收藏數為正式門檻；維持正常成功組訓練及獨立收藏複習。
2. 分析收藏案例的單特徵、兩兩共現及未來三項以上組合、相對頻率及不同年度／產業／大盤情境。要區分常見與真正具有辨識力的特徵；收藏頻率不是勝率，沒有曝光分母時不得宣稱收藏率。
3. 用原始日 K、成交量及可得時點資料將主觀描述轉成明確、可重播的量化候選。例如低點墊高用波段低點、均線收斂用 EMA 間距／斜率、量縮整理用前期量比、回測支撐用距離與守穩條件；具體週期及閾值待研究及預先凍結，不直接把主觀文字當策略。分開 T−1 事前型態、T 收盤爆量紅 K；盤中只能使用當時可得資料。可與原副線規格 F01～F18 特徵候選對照。
4. **獨立比較，而非只回測收藏成功案例。** 比較收藏成功組、非收藏成功組、同期失敗／普通及全體符合爆量條件的母體；未被收藏不代表失敗，曾曝光與尚未曝光要區分。控制年度、個股、同日群集、產業、爆量倍率及位階，避免選擇偏誤、事後偏誤與重複訊號。先建立少量候選規則，再由主線用不同年份及真正未看過的樣本驗證。
5. 主線正式驗收及使用者批准後，以 E0～E4、扣成本淨報酬率 %、固定本金新台幣損益、30 萬現金組合及最大回撤與既有選股基準比較；R 僅供風險診斷。只有可穩健改善且能即時、合法、穩定取得所需資料的規則，才可提案加入正式 `pattern_scanner_stage1_integrated.py` 作為快速掃描條件；實際修改須另經使用者批准。未通過則保留研究紀錄，不納入正式掃描器。

**現況及接手入口：** [PR #188](https://github.com/jaychung0517/Line-Bot/pull/188)、[我的最愛完整繁中手冊](training_app/FAVORITES_STAGE1_ZH.md)、[收藏核心程式](training_app/favorites.py)、[資料庫遷移](training_app/sql/favorites_schema_migration.sql)、[測試](training_app/tests/test_favorites.py)、[Streamlit 入口](training_app/app.py)。GitHub 已有收藏、標籤、多選、單標籤／兩兩共現、匯出及跨裝置保存程式；依 11/26 既有對話驗收紀錄，收藏跨裝置正常且 326 題及舊進度保留（本輪未重新連線 Supabase 核實目前題數與收藏數）。另有 2022 年 66 題私人 Drive 待發布，非現有題庫；應按新舊圖庫隔離、個案 QA 及發布批准規則處理。若新部署尚無收藏表，才需由管理者執行一次 SQL；已有表不必為自訂標籤重跑 SQL。後續三項以上統計、獨立標籤字典、共同型態量化、主線對照與選股整合均未證實完成。本次僅補文件，沒有讀取私人收藏內容、修改資料庫、發布新題或啟動主線回測。

### 4. 最新資料清冊與尚未解決的驗收問題

| 項目 | 目前已證實 | 缺漏／限制 |
|---|---|---|
| 個股來源回覆 | 四期間各 2,176/2,176，合計 8,704/8,704 | 來源請求收齊不等於完整個股交易日或歷史母體已確認 |
| 個股原始價量 | 4,898,649 列；4,733,757 列符合基本價量規則 | 基本規則通過不等於官方逐列核實、無公司行動或可成交 |
| 行情品質分類 | 33/33 封存批次；164,892/164,892 異常列已分類 | 正式判定 1 列，164,891 待審 |
| 缺列 | 642 段、13,636 個股票交易日；4 段有日期線索 | 線索不等於完成正式判定 |
| 歷史身分 PIT | 247 個 2020–2022 零行情優先代碼；281 筆最新候選事件；84 碼有 TWSE 日期事件、68 碼有研究期前終止上市線索、89 碼無可歸類線索（類別可能重疊） | 完整身分區間正式通過 0；全市場逐日分母未定。舊年表 297 筆日期事件與最新 281 筆候選口徑不同，不可相加 |
| 公司行動 | 1,278 筆股利決議；1,277 筆有董事會日期、551 筆有股東會日期 | 實際權益正式驗收 0；缺生效日、支付、每股現金、配股、減資、分割等 |
| 大盤 TAIEX PRICE | 交易日及收盤 2,646/2,646 已官方核對 | 開高低收 208/2,646（2026 年 208/208）；2016–2025 尚缺官方佐證 2,438 日，現暫緩 |
| 全期整合 | 尚未通過 | 禁止宣稱正式十年回測或長期穩定正報酬 |

異常列分類（11/30）：量額皆正但 OHLC 次序異常 84,516；量額皆正但含零價 23,848；量額皆零且價格全零 32,142；量額皆零但混合價／次序異常 24,386。已正式核實 2314 台揚 2026-11-10 一般交易時段整日停牌（官方停牌期間 11/10 08:00～11/11 08:00），其餘未正式判定；不能把全部零行情當停牌。

大盤收盤 EMA 可獨立處理：用一般加權股價指數（非含息報酬指數），足夠暖機後可算 EMA20/21/23、斜率及市場狀態。盤中訊號只能用前一交易日已知收盤 EMA。ATR、跳空、盤中高低等需要尚未完整驗收的 OHLC。若比較濾網是否提升報酬，須有同一批已驗證交易的配對資料；目前未核實合格樣本數，最多做受限探索，不能外推全市場。

### 5. 資料收集歷程：已嘗試、失敗原因、修復及可重現證據

| 問題／歷程 | 已嘗試與結果 | 接手注意 |
|---|---|---|
| 歷史資料難取得 | 先從近一年、三年、五年開始；FinMind 免費註冊 Token 收集原始日 K、再延伸至 2016。官方 TWSE/TPEX 歷史資料存取與授權另核對 | 不能用今天的上市清單代表過去；不要將非交易日、零回覆直接當作缺行情 |
| FinMind 額度及速度 | 舊 pilot 每批 15 股＋5 大盤；PR #186 改最多 375＋125＝500；後續採共用每滾動小時 550 次安全上限（原紀錄服務商註冊上限 600、保留 50）。歷史與每日同步共享額度，guard 會讓位、成功 run 可能 0 GET | 這些是歷史設定與最新保護原則，修改前先讀實際 workflow/帳號即時額度。不重抓已驗 SHA 的來源；不繞過限流、不多帳號規避 |
| Actions 排程間隔／空跑 | 早期 cron :53、日同步保護、idle 與額度 guard 造成間隔；11/30 06:53 run #46320276426 排隊取消無 jobs，08:41 後未見對應 QA schedule run（截至 10:30 查核） | 原因未證實，先比對 schedule/dispatch、queue、concurrency、事件與 guard；綠燈不等於有增量 |
| Drive OAuth 與 checkpoint | 早期測試 OAuth 有七天問題；11/25 使用者完成長期授權。#46123914396、#46222009162 在 TradingDate／checkpoint 恢復 HTTP 404；以已知 Drive 永久備份與 SHA 恢復。#46255009529 的 Actions OAuth 看不到 Work 上傳 ZIP，但獨立讀回原件無損 | 驗證實際執行身分、資料夾、檔案 ID、scope、分頁及 readback；長期授權不等於永不撤銷。不能將權限錯誤當資料不存在 |
| 大盤官方歷史檔 | #46215995850、#46233740768 封存五成員相同，只核對 10 日；舊開放 API 僅當月、歷史匯入為空。PR #193/#194 改用 TWSE Fact Book #2.03 歷史價格指數交易日及收盤＋官方月報對照，#46255274101 先核實 2,530 日。使用者補 2026 年 1、2、3、4、5、8 月原始 CSV 後全期收盤 2,646 日通過；補 6 月後 OHLC 208 日 | 資料集 11755（MI_5MINS_HIST）及 11672（FMTQIK），年報日表只能核對日期及收盤；2026 年 OHLC 已通過，歷史 120 月原件尚待有權使用的來源。文字擷取件與原始 CSV 證據層級須分開 |
| 歷史身分及櫃買公告 | TWSE 年度上市／終止上市事件可作日期線索。TPEX DSP 公告 11300110841、11300095221 直讀 HTTP 403，已停止；另 storage 公告 11502017631 同為 403 暫停 | 試查 [政府開放資料 11543](https://data.gov.tw/dataset/11543)、[48665](https://data.gov.tw/dataset/48665)、可合法下載的官方歷史檔或人工授權原件；不得繞過 403；搜尋索引不算正式原件 |
| 公司行動 | OGD31612 取得 1,278 筆決議；已新增歷史除權息計算結果 CSV 匯入能力。當期除權息預告無研究期內命中 | 決議、參考價與實際支付／股數不同。需要歷史實際除權息、減資、分割、配股、權益與時間；當期資料不能倒推全期 |
| 停牌資料 schema | #46271554797 錯誤 Missing official fields: SuspensionDate, SuspendDate, 暫停交易日期；PR #198 改政府開放資料 11677 的官方 CSV，CI #46319851531 12 項通過；原檔 SHA 已保存 | 現有修復只證實一個正式停牌案例；不能擴大解釋成歷史停牌齊全 |
| 行情異常 | PR #198 後 #46319889881 → #46320044707 → #46320192499 → #46320422895 逐批完成分類，無補價或重抓。最新 Drive checkpoint plan 為空；其他 PIT／權益／停牌來源有 23 小時冷卻或無新輸入 | 不要再空跑相同分類。優先離線檢查欄位映射（open/max/min/close）、單位、解析與原始 JSON，抽樣比對同期官方價量，確認是否為上游值、欄位或規則錯誤，這些根因尚未證實；分批正式採認，不假定整類相同 |

詳細時間、下載紀錄、修復及附件：[11/22 下載方案](https://github.com/jaychung0517/Line-Bot/issues/181#issuecomment-7072771014)、[11/23 額度調整](https://github.com/jaychung0517/Line-Bot/issues/181#issuecomment-7098461525)、[11/25 恢復與補檔](https://github.com/jaychung0517/Line-Bot/issues/181#issuecomment-7161923880)、[11/29 官方補證](https://github.com/jaychung0517/Line-Bot/issues/181#issuecomment-7254900770)、[11/30 四路修復](https://github.com/jaychung0517/Line-Bot/issues/181#issuecomment-7264103664)。

### 6. 私人備份與重現入口（僅授權帳號）

| 來源 | ZIP SHA256 |
|---|---|
| [大盤全期逐日驗收 v3](https://drive.google.com/file/d/1ORoDxG8Xi4J5VZOc6DOZg1mlneJXKtEq/view) | `52bbcfe7e471d9d65e8c71df66eba395bb40379531f9f15b557fdf54a4786b21` |
| [個股三路 QA](https://drive.google.com/file/d/1vCEx4TVXDGXNBWiJBLe1n5O6cf5mKy8B/view) | `71ad6a0155b722a8066637c021bcc4973a8e8eabed073c492d39f72da5fa3ff0` |
| [最後分類 checkpoint](https://drive.google.com/file/d/1Rwj2MPTViJjjACZzSOkM3B96JkdyrGg3/view) | `9ccb8c65794c64645b0f789fcd9eaf620304d963859c0b4cb4faf4de213e19d7` |
| [2314 正式判定原件](https://drive.google.com/file/d/1vvXBoOOW_BPIDB2zlmyieWrqs_PYZ2GP/view) | `4a2c1881bbab8af197a688614c40b59c6755d5a201a092f30fa25b3d7ad61346` |

[11/30 驗收 PDF](https://drive.google.com/file/d/1UR0GPlQtCxFnkyJHtFWUPbK-5Q-PFRa-/view)；[第一階段私人圖庫](https://drive.google.com/drive/folders/17wokjKVl6kLqR9ONG1cLZ6VeAZUe8icI)。雜湊為既有已讀回紀錄，接手時仍須獨立下載、重算 ZIP CRC、整包及各成員 SHA、核對 manifest 與版本；GitHub Actions artifact 有期限，Drive 才是長期原件來源。不得公開資料、分享密鑰或把權限不足當資料遺失。

### 7. AI 接手：最小必要下一步與回報規則

1. 讀 Issue #181、分支 QA JSON、現有 workflow、最新 run/jobs/steps/artifacts、Drive 原件；確認來源版本與 SHA，不用舊摘要推斷新進度。先確定是否有新輸入、執行中工作、可恢復 checkpoint。
2. 主線：按四路獨立驗收。優先解決 PIT 歷史有效區間、公司行動實際權益、個股異常與缺列。可按異常類別、年度、市場抽樣比對，驗證共同根因後設可重現的批次規則，保留例外。對尚缺官方原件的項目列精確網址／年份／月份／欄位／需要的授權；優先合法開放來源，其次有權人工下載／授權資料，不重複碰已停止的 403。大盤歷史 OHLC 暫緩，收盤 EMA 可獨立驗算。
3. 副線：提出隔離的個案 QA／可用窗掃描，先算最近一年候選及各原因排除數；抽查成功與失敗窗格，再確認是否擴充、生成、發布，不依賴主線全期驗收或覆蓋既有訓練紀錄。不能把 4,733,757 列直接換算成可用案例數。尚無新合格案例數。
4. 來源新增先存原始未改動檔、URL、取得時間、授權依據、schema、涵蓋日期與 SHA，重播比對後才更新 QA；不補造停牌、價格、歷史身分或權益。相同根因累計兩次停止並回報可行替代方案；首次需人工解除即通知。無新增證據時不空跑。
5. 既有每小時 :30 監控應分開列排程標籤／實際查核起訖、最新相關 Actions run 起訖與狀態、Actions 發布時間、進度檔最近 Git commit、Issue 交接時間；舊資料或無法讀取須明示。若沒有專用工具，可在有授權時從 GitHub API 讀 repo actions/runs、commits 與各 run 的 jobs/artifacts。每輪回報正式增量、剩餘、證據、下一步；不把成功的 run、分類完成或備份存在當作正式 QA 通過。
6. 時間基準：11/30 #46320422895 06:55:12～06:57:08，06:57:04 Actions 發布；06:58:50 [進度 JSON commit c620f88](https://github.com/jaychung0517/Line-Bot/commit/c620f882d30c93ff0a46e2b66dfa3c26ce64d7b2) 補 2314 判定；08:52:22 Issue 交接只改監控讀法；10:27:03～10:27:30 實際查核沒有正式增量。[時間更正紀錄](https://github.com/jaychung0517/Line-Bot/issues/181#issuecomment-7267240835)。
7. 接手成果用繁體中文記錄，區分已驗證事實、待確認、缺漏、修復、等待 Actions、人工處理、可開始正式回測及下一個最小必要步驟。只新增真實進度，保留歷史資料；PDF 黑色文字。正式回測仍須全期 gate 通過及使用者批准。本節為文件交接，不代表已執行副線新工作或改動任一程式。

---

## 檔案
- `pattern_scanner_stage1_integrated.py` — 由使用者 `pattern_scanner_stage1_optimized(5).py` 重建；保留原策略、LINE、MIS/Yahoo 資料層
- `crt_tbs.py` — 單日與五日合成週 K，預設 **當日刺破 + 當日收復**；可設定 body 分離模式
- `momentum_strategy.py` — 動能量價突破
- `snapshot_store.py` — 盤後成功且覆蓋率達門檻才更新最近 30 個實際快照日期
- `backtest_patterns.py` — 日K事件研究，次日開盤進場，扣費用與賣出稅；不模擬盤中精確成交
- `stock_scorer_integrated.py` — 基於使用者原 `stock_scorer.py`，自由輸入評分與 GitHub 快照歷史/策略回測
- `.github/workflows/stock_scanner_integrated.yml` — cron-job.org 發 `repository_dispatch(test-scanner)` 原方法不變
- `tests/test_strategies.py` — 合成K測試

## 部署
將 `stock_scanner_integrated.yml` 放到 `.github/workflows/stock_scanner_integrated.yml`。首次上傳時，把原來的 `stock_scanner_test_fixed.yml` 停用或移除，避免同一次 repository_dispatch 跑兩個掃描、發兩次 LINE。確保 Actions 有 Contents write 權限。

`pip install -r requirements.txt`，`python -m pytest -q tests/test_strategies.py`，`python pattern_scanner_stage1_integrated.py`。

STREAMLIT: `streamlit run stock_scorer_integrated.py`。
跨 repo 讀取 GitHub 快照設定：`SCANNER_GITHUB_REPO=owner/scanner-repo`、`SCANNER_GITHUB_BRANCH=main`。私人 repo 需將 `SCANNER_GITHUB_TOKEN` 設在 Streamlit secrets 或環境變數；token 應僅擁有快照 repo 的 Contents read 權限。

## 策略與限制
- 單日／五日合成 K：實體跌幅>=5%、實體占全振幅>=60%、靠近低點收盤，五日合併另要求至少3次逐日收盤下跌。這些是**可修改研究門檻**。
- 預設 `CRT_TBS_MODE=wick`：形成 K 後 1-3 日內當日跌破 CRT low 並收回，且同一區間此前未被 sweep，成交量只影響分數。
- `CRT_TBS_MODE=body`：前一已完成日K收破 CRT low、次日收復；此為研究報告變體，**不是使用者指定預設**。
- 不以300,000元或手續費折數限制掃描訊號；所有策略返回停損參考價，交易須自行衡量。
- Streamlit 預設本金30萬元、2.8折；原本的「技術分數回測」最低手續費仍未納入，新的策略事件回測有獨立 min fee。
- 正式快照僅在台灣時間14:10後、有效今日MIS資料與實掃比例均>=80%時寫入。每日最後一次合格執行替換當日檔案；同日覆蓋率更低不覆蓋。
- 沒有整合市場交易日曆判斷是否「缺漏」交易日；30個檔案是最近30個有成功掃描的日期，若某交易日失敗將沒有快照。
- 目前不包含回測的實際滑價、漲跌停無法成交、除權息調整及成交順序。請先在模擬環境驗證。


## 副線研究：互動式 K 線決策訓練（V1.2｜四模式）

- **訓練程式：** training_app/；詳細中文說明請見 training_app/README.md。
- **第一階段｜成功組：** 只看成功案例，按「揭露複盤圖」後再「下一題」。
- **第二階段｜失敗組：** 只看失敗案例，操作同上。
- **第三階段｜進階組：** 混合所有*訓練案例*，保留買入／不買及獨立練習統計，但絕不使用保留的實戰驗收案例。
- **實戰驗收｜匿名混合：** 同樣使用買入／不買與決策統計，但用獨立保留題庫，與進階練習成績完全分開。選擇後才解鎖複盤圖。
- **版面：** 預設桌機、iPad、iPhone 緊湊自適應，圖片依視窗高度縮放，可切換放大。
- **16 案例試用：** 現有 8 成功＋8 失敗、共 32 張圖片；其中 12 個案例進入訓練（成功 6、失敗 6），另保留 4 題測試驗收介面。這 4 題不足以證明真實交易效益。
- **Drive 自動載入：** 可在私有 Streamlit 設定唯讀服務帳號與來源資料夾後，自動載入固定 16 案例 ZIP，免每次手動匯入。ChatGPT 的 Drive 連線不會自動給 Streamlit 權限。正式「所有案例」動態索引及每日 200 題尚待擴充。
- **績效資料：** 第一版只具 8 模式淨 R 摘要；淨報酬率 % 與固定本金損益元欄位已預留，待主線相同出場與成本計算結果同步，**不可直接從 R 推算百分比**。
- **資料保存：** 練習進度及驗收決策保存在本機 SQLite；私人 ZIP、解答、金鑰不加入 Git。無 LINE 推播、無券商交易、不改正式掃描器及任何原本 GitHub Actions。
- **啟動：**

    python -m pip install -r training_app/requirements.txt

    python -m streamlit run training_app/app.py

- **開發原則：** 先確認 16 案例功能／不同裝置樣式，再擴充每日 200 成功題、第二階段另加 200 失敗題、進階組多類型，並保持未揭露的獨立驗收資料集。

- **Google Drive OAuth 個人授權：** 因 GCP 安全政策可能禁止服務帳號金鑰，可使用本機 Desktop OAuth 取得離線憑證；詳見 [繁體中文 Drive OAuth 設定手冊](training_app/DRIVE_OAUTH_SETUP_ZH.md)。憑證只存私人 Streamlit Secrets，不存 GitHub；Testing 授權有 7 天期限。

## 私人圖庫容量與同步（新增）

以 Google Drive 永久保存原始圖庫、Google Apps Script（個人授權）把已核對的 PNG 逐批上傳 Supabase **Private Storage**，再由私人 Streamlit App 逐張讀取；Supabase PostgreSQL 繼續保存練習紀錄。首批 16 案例 32 張 PNG 約 5.94 MB，不公開研究圖庫、不依賴 Streamlit 七天測試 OAuth。

目前只完成首批 16 題的同步模組，還沒有啟用新的 Apps Script 或將私人 Storage 金鑰設定到使用者環境；請依 [繁體中文 Private Gallery 部署教學](training_app/PRIVATE_GALLERY_STORAGE_ZH.md) 配置。正式數百題擴充需驗收合格的新批次，不能把未驗證事件自動當題目。此功能和原本掃描器、LINE、Kronos、研究排程相互隔離。

### K 線決策訓練副線｜第一階段成功組（2026-11-18）

目前以已核驗成功題為主，從初始 497 筆成功候選中先製作 320 題可發布的新訓練案例，加上原先 6 題成功訓練；新題仍是探索用途。失敗組、1R～2R、進階混合與新保留驗收先封存不開放。主線行情收集與回測不變。

**[第一階段成功 320 題同步操作與 QA 說明](training_app/STAGE1_SUCCESS_320_README_ZH.md)**。此版本新增獨立的 Google Apps Script 同步器（NextRound.gs），不影響正式選股程式、LINE 推播、Kronos 或 Supabase 已有訓練紀錄。
