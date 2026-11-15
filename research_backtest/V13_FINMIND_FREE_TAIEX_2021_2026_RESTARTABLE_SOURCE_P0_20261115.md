# V1.3 P0｜2021/09～2026/11 一般加權「價格指數」原始來源逐日收集（獨立、非交易）

**最高優先：先取得並完整驗收價格指數原始日資料；在2022～2026全期未通過來源/日曆/官方交叉對帳前，暫停新增任何M0～M3市場EMA回測績效及排名。** 保留E0～E4和型態、個股EMA20、量倍率以前全部研究，不變更正式選股與LINE/Kronos。

## 新證據：已在2026-11-15實際取得真實價格指數，不是含息報酬指數
- [Run #43688304086](https://github.com/jaychung0517/Line-Bot/actions/runs/43688304086)：使用既有FinMind Free秘鑰，僅1次 GET `TaiwanVariousIndicators5Seconds`，T=`2026-11-13`；原始JSON逐字節SHA256 `881236b181fe3bc0a38d8e13ba5c2931d27597298704664855517a42324d2077`，原始共**3241筆**，09:00:00到13:30:00，最後 13:30:00 `TAIEX=43675.12`，與官方[證交所每日市場成交資訊](https://www.twse.com.tw/zh/trading/historical/fmtqik.html)公布的**一般加權價格指數**2026-11-13收盤43,675.12一致。原始私有Artifact #14151740288、獨立第二Job SHA重播及既有Google Drive私有備份成功，**只證明此一日來源**，未證明整段完整。
- 政府OGD11755最新月份授權，不等於TWSE網站歷史月份可大量自動擷取；網站使用條款第6項限制未經同意的程式自動化網站下載。此方案**不向TWSE網站自動下載**，而使用使用者既有FinMind Free正規API限額，不依靠FinLab付費授權，也不把`TaiwanStockTotalReturnIndex`的報酬指數誤認價格指數。
- 已SHA驗證獨立原始`TaiwanStockTradingDate`候選日表：2022 **246**、2023 **239**、2024 **242**、2025 **243**、2026至11/13 **208**，合計 **1178日**；2021/09～12 **84日**暖機，共約1262日。注意此供應商日期表還含2027預排，已裁切2026/11/13，並非官方完整交易日證書。

## 這輪 GitHub 僅增加新獨立來源自動化，不碰其他程式
- `research_backtest/v13_finmind_free_taiex_2021_2026_resumable_collector.py`：從**原始日曆ZIP SHA鎖定**產生日清單；首輪僅五筆跨年代`2022-01-03/2023-01-03/2024-01-02/2025-01-02/2026-11-13`做既有免費API來源歷史可用性驗證。只有五日全部有13:30有效加權指數才容許下一次歷史批次；不檢查完直接一次性發上千請求。
- 每次最多 **175** 個單日來源 GET（低於既有FinMind Free已測試的每小時登入額度），至少1.5秒間隔；保留原始5秒JSON和逐檔 SHA，單檔上限3 MB；遇402/403/429立即停止且不重試。獨立原始資料state累積SHA/目標日期/檔案所在run-id，已驗證/待人工稽核日期分類；資料格式/13:30缺失先標審查不誤當零訊號。
- `.github/workflows/tw_volume_v13_finmind_free_taiex_historical_source.yml`：首合併main時只做5日pilot；其後單獨新GitHub排程每小時17分，檢查其他同repo Actions是否忙碌，忙時讓行；只讀先前私有checkpoint續接不重抓，原始來源、state與QA分別14日私有artifact並用原有OAuth上傳私人Drive永久保存；獨立job無新API請求再驗原始JSON SHA。不修改原2020～22補歷史工作流程、原掃描器等任何現有workflow。
- **資料來源初步有效 != 完成官方全期驗收。** 每一日13:30只是可用的收盤候選，完整下載後仍須與TWSE授權的價格指數抽樣逐年核對、官方交易日與特殊開休市、逐月連續性、最新來源訂正。已存在 `research_backtest/v13_taiex_spot_index_2022_26_source_acceptance.py` 正式來源驗收閘門，在最終`SOURCE_ACCEPTED`前不啟動市場EMA策略實測。

## 安全範圍
只用FinMind Free使用者既有憑證/授權的API與既有Drive OAuth；不重抓個股K線、不更動正式 `pattern_scanner_stage1_integrated.py`、`stock_scanner_integrated.yml`、LINE、Kronos、券商、密鑰設定及舊監控任務。使用者另有較多緊急工作時，此資料源工作流程主動避開同儲存庫的執行。

排程可能有GitHub Actions觸發延遲，實際來源成功以每次run/artifact和QA為準，不得宣稱執行必定準點或自動完成全部來源。
