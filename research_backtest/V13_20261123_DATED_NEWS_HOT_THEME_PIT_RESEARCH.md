# V1.3｜2016–2026 當時新聞熱題材 × 爆量前型態 × 大盤 EMA（2026-11-23）

## 本輪實際核對的資料及連續性
- 最新 2017–19 歷史股票來源 [GitHub Actions #45097844466](https://github.com/jaychung0517/Line-Bot/actions/runs/45097844466)（2026-11-23T02:01Z）新增 15 個候選股票代碼，9,548 原始股價列；累積 **154/2176**、剩 **2022**。2016-2021/08 TAIEX **49/1384** 候選交易日，本次新增 **5**、剩 **1335**。source SHA/獨立重播/私人 Google Drive 備份步驟均成功。GitHub hourly :53 UTC schedule 存在且近 24 小時正常觸發；但 GitHub best-effort 可能有 skipped 時段，不能聲稱每小時一定下載。
- 2017–19 stock **完成2176碼來源回應**後才會依 [#184](https://github.com/jaychung0517/Line-Bot/pull/184) 的 fail-closed gate 自動切換 2016 Stock 來源階段。2016 個股尚 **0 / 2176 attempted**；源完整 ≠ historical issuer-day ordinary-share PIT 充足。
- 近期 Balanced Daily 原工作仍在 main 依既定時間排程，最新已見的成功 #44963352105 日期為11/22台灣 07:45；當日 (11/23台灣 13:41) 尚未到17:30收盤確認的候選晚段，不能誤認每日下午都該有新 daily snapshot。原掃描器為獨立 workflow。
- 每小時監控與雙小時唯讀回報啟用，連線失敗時必須標示監控未知，不能改稱來源損毀。

## 本輪合法的「歷史新聞當時熱門題材」索引
- 新增 `research_backtest/data/v13_news_hot_industry_2016_2026_evidence.csv`，**28 篇同年度且可追溯 CNA 原始新聞**，涵蓋2016–2025十個完整年度及2026至11/20。只存日期、標題、URL、題材名與報導性質，不複製新聞正文，未證明全部市場主流或「當年第一熱門」。
- 主題粗分類：2016 VR/AR；2017 記憶體、漲價零組件；2018 MLCC；2019 5G/PCB；2020 生技防疫／宅經濟；2021 貨櫃航運／元宇宙；2022 電動車／軍工；2023 AI伺服器/散熱；2024 AI液冷／重電；2025 機器人／AI電源散熱／CPO；2026 記憶體/光通訊CPO。
- **年度主題僅事後敘述**，不能把2023年7月 AI 股票報導倒填2023年1月。在研究訊號 T，`hot_news_asof()` 只用 T−1 **嚴格之前**有來源日期的報導（未知內文更新時刻，一完整交易日保守延遲），預設有效126個日曆日，建議90/126/180三個穩健性版。產業候選與產品題材分類不等於公司正式 TWSE/TPEx 產業類別；`research_theme_join()` 需要獨立同時有效/事前發布的 issuer-theme 區間證據，否則 UNKNOWN。不讀T/T+1未來資料、不替受訪股票建不存在的 PIT。
- 新增 **9項不連網的合成回歸測試**：未來新聞、T−1新聞、公司未來身分、年度前溯、來源URL/年份驗證等。新聞檔與 QA/PDF 亦另存使用者既有私人 Drive，見下方。

## 新的實際資料品質檢查，不是新績效回測
- 從原私人研究 ZIP `TW_V13_2022_2026_Explosion_Industry_Classification_Private_20261115.zip` 讀取 **171,034筆** 爆量信號（2022/01/18～2026/11/13；2022 27,779、2023 34,163、2024 34,101、2025 36,249、2026 38,742）。當時產業來源 `category_asof_source` 有 **160,878/171,034（94.06%）** 為「資料不足」，其餘 10,156 亦未通過完整歷史 issuer-day PIT；欄位 `category_current` 是 **2026公司快照**不可當2022/2023歷史分類；既有舊模式只有 `net_R` 非可直接採用扣成本淨 % / 30萬現金帳。
- **研究結論：目前不能從新聞+當年個股型態+TAIEX EMA 過往資料推出任何已經樣本外/跨十年證實的長期正淨%組合**。不要把已反覆用過的2022–2026資料當盲測期間。

## 下一階段完整主線 — 規則事前註冊
A 全市場、B 新聞熱門題材、C 熱門×低價位/回測承接、D 熱門×突破/高價位；各以 T−1 事前可量化型態（Spring、FVG、支撐壓力互換、NR、錘頭等） × 當日紅K爆量（對昨量／事前5日均量／事前60日均量任一≥2倍，盤中預估量只在當時可得時）× 個股EMA20/21/23位置距離斜率 × **一般TAIEX「價格」指數**EMA5/10/20/21/23多空/乖離情境 × 有有效日期之新聞及股票歷史題材成員映射 × E0～E4/結構R0/條件時間停損/E3 25/25/50（第一腿後含成本保本，次日生效）進行多年度比對。以扣手續費稅滑價後 **淨報酬率%**、30萬固定本金 **台幣P&L/portfolio NAV 最大回撤**排名；R只輔助診斷；5%/10%大贏家剔除、同日配對、不同市場 regime、真正未見樣本外。公司權益與完整歷史PIT未過則結果標 **EXPLORATORY_ONLY**。

## 私人來源及可重現研究成果
- [4頁繁中 PDF／28 篇原始連結](https://drive.google.com/file/d/19IcBHHTcNA9KcANvZAN17SX4So3_ZGfl/view)
- [完整可重現 ZIP：原 CSV、Python gate、9 tests、QA/SHA256SUMS、PDF](https://drive.google.com/file/d/1ZHZAiAyvxSf3z6ROEsCeZmmcUS1OGeVs/view)
- [獨立新聞 CSV](https://drive.google.com/file/d/1Xj_mF8ZQ8UKcdPU9BUPH7feNWT1ygkZF/view)
- ZIP 經 owner-private Drive 重新讀回，位元組 SHA256 `40ea3ef57f420a0d056b77acf5341c3a24caf21c8e240bd3a3ba1590b8dfdbdc`、ZIP CRC 與全部 6 個內部 SHA256SUMS 一致。PDF readback SHA256 `b363c2430615551f6a58a3933d9695b9dcb3dc1a9c37d97914c8c6d32c34b9b6`。
- 待新增產業/新聞成果只需更新研究型新檔，不得改正式 `pattern_scanner_stage1_integrated.py`、`stock_scanner_integrated.yml`、LINE、Kronos、Google Secrets、既有 source ZIP、券商或原定時間監控。
