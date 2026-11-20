# V1.3 台股研究｜2026-11-20 品質稽核、2017–2019來源試點及金額主績效

## 已核對私有來源 checkpoint

2020–2022（owner Drive： https://drive.google.com/file/d/1xKx9GbXMR3soyY1t3nT0BsqRoyj-QnkB/view ）：
- 2,176/2,176個候選代碼均有來源API回覆；1,929個有重播價格，247個需要審查。
- 來源列總計1,356,939，其中1,310,935列為有效價格候選；46,004列不能直接投入K線模型。
- 歷史普通股身份與完整公司權益、500根暖機均未通過；品質 gate = STOP_REVIEW_REQUIRED。

2023–2026/11/13（owner Drive： https://drive.google.com/file/d/1O_OyDKBBTEw6pvO9tpr2Jq7x0ZPiauOj/view ）：
- 2,176/2,176候選代碼回覆，2,031個有價格，145個需要審查。
- 來源列1,826,075，有效價格候選1,786,641，不合格或不可直接價格化39,434。
- 來源回覆不代表已驗收每個當時的普通股或除權息權益。

最新增量 #44598443075：
- GHA source-balance與independent replay成功；三個私人Drive永久備份的各原始成員byte SHA256對GitHub Artifact一致，Drive包多一個完整性manifest，整包ZIP SHA不同是打包差異，不是資料改動。
- 2026/11/16個股已回覆2,176；2026/11/17回覆74；合計2,250。
- TAIEX價格指數候選11/16及11/17兩日，12次缺價格、10次零活動，SOURCE_DATE_ALIGNMENT_COMPLETE=false。
- 正式普通股PIT及全期官方加權價格指數驗收都沒有通過。

## 更早年份來源工作

新獨立2017–2019 FinMind Free來源pilot：之前必須驗證SHA-pinned 2020–22 checkpoint，至少1,900檔已重播價格、100萬以上有效價格候選；單輪最多20次API、預設10次；新命名空間不碰2020–26既有state。原本個股/大盤每日排程及quota優先，只有其他Repo Actions閒置才嘗試新來源。產物是私人原始JSON、state、QA，永久Drive與14天GHA兜底。新來源僅供EXPLORATORY，不能稱正式全市場或已完成長期獲利回測。

FinMind官方TaiwanStockPrice 2026/11品質報告顯示服務史料最早1999-01-05，Free註冊會員API限600次/小時及非商用授權。參考 https://finmind.github.io/DataQuality/TaiwanStockPrice/ 與 https://finmind.github.io/Pricing/ 。

2017–2019大盤來源可以使用TWSE 1999年起公開「一般發行量加權股價指數」歷史資料作獨立校驗，不可用含息報酬指數。官方網站使用條款明確限制未經同意的自動化擷取，故不得透過普通歷史頁批量爬蟲；應先核實合法開放資料API/授權或由使用者手動下載原始檔，再以逐月日曆和SHA驗證。參考 https://www.twse.com.tw/zh/indices/taiex/mi-5min-hist.html 及 https://www.twse.com.tw/zh/terms/use.html 。

## 金額／百分比主績效（R僅風險效率）

新研究模組 v13_net_money_primary_ranking_gate.py 強制：
- 必須提供扣除每腿佣金、賣稅後的 net_profit_ntd 與 net_return_pct；R不能代替任何一項。
- 未進場、右設限、身份未知等事件損益及%必須是null而非0。
- 已完成交易需檢查固定本金與TWD／%算式一致，並保留全年訊號、未平倉、各年完成比例。
- 只有逐腿實際股數費稅、E3分批及保本next-session、所有未平倉市值、完整每日NAV、歷史PIT/公司權益、正式一般加權指數、真正OOS全部驗收過關時才能按投組總淨報酬%、淨台幣金額及最大回撤排名。
- 一律不能用固定金額風險決定每檔部位，R只作結構風險/圖庫參考；不能把已完成者均值冒充全投組績效。

本次不宣稱已找到經真正未見樣本驗證且能長期正報酬的策略，正式 scanner/LINE/Kronos/secrets/原有排程均未修改。
