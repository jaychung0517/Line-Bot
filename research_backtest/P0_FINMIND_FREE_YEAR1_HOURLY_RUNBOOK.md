# P0 FinMind Free 台股全市場一年原始來源每小時下載／驗收

## 使用者授權的目標
先下載 2025-11-13 至 2026-11-13 所有當時曾上市 TWSE 及上櫃 TPEx 普通股原始 OHLCV，包含歷史下市、轉板及合併；對事件前至少 500 根有效日 K 暖機，先向前取得 2023-01-01 起的歷史。全市場日 K、歷史股票身分、停牌/無成交/公司行動/後續出場完整驗收後，才做第一次正式全市場策略研究。候選股票清單不是經證實完整的 ordinary issuer-day PIT universe，切勿將原始資料下載完成即當成策略勝率或報酬結果。

## FinMind 合法 Free 額度與進度
FinMind 官方公告 Free 無 token 上限 300 API GET / hour，登入會員附有效 token 為 600 GET / hour。官方文件：
https://finmind.github.io/Pricing/
https://finmind.github.io/quickstart/
https://finmind.github.io/login/

此獨立研究工具使用已在原正式研究 workflow 支援的環境 Secret FINMIND_API_TOKEN；若 GitHub 沒有設定，**不代表已登入網頁就自動享有 600 次**，程式安全退回匿名額度。本模組預留其他用量：有 token 最多 570 次 / rolling 3600 秒，無 token 最多 260 次 / rolling 3600 秒（若其他程式共享 token 用量已高，FinMind 真正回覆 402/429 就立即停止、下輪恢復）。只有 4 位數 TWSE/TPEx 或歷史 delisted 候選代號的原始資料 GET，無 Backer/Sponsor API、不訂閱、無任何交易程式或下單。

## 可持續運行與資料品質
GitHub 原始私人 Artifact #14040307111 (TaiwanStockInfo, ZIP SHA dbd05b027814c7adcfdae8a96be631298bb85f0b508f73b07447b70787b48fe0) 與 #14038697023 (TaiwanStockDelisting, ZIP SHA 7bb132dcf98d67f984b738304d2c3734c84e4eb4a68fa4fafa7e43989409e335) 為 SHA 鎖定的種子來源。每一檔日 K 使用 FinMind Free TaiwanStockPrice、data_id=該代號、start_date=2023-01-01、end_date=2026-11-13，不做少數個股報酬／型態分析。覆蓋尚未核對歷史 issuer identity、code reuse、普通股類別、所有 IPO 與下市來源，因此不能宣稱完備。

研究 workflow 每小時 UTC :22 的 GitHub Actions schedule（台灣時間同為 :22），初次 merge main 也會觸發，亦支援 manual dispatch。GitHub 排程可能延誤。固定的單一 concurrency、累積 state 中每筆實際 HTTP 發送秒數的 rolling 3600 秒窗、前一批已取得 source-code 清單與 SHA 可防止重複/太快請求，且真正 provider 402/429 立即停止；本輪之後驗證原始 SHA 不額外使用 FinMind 額度。每批各有私有 raw 14 日 Artifact、來源 QA Artifact 與固定名稱 cumulative state Artifact，下輪先取最新 state 才下載剩下股票；來自同一帳號其他應用程式的用量仍可能使服務提前拒絕。

每批原始回應 JSON 整包保存，包括日期、開高低收、成交股數、成交金額，保留沒有有效價量、資料格式異常和歷史上市/下市身分不明的標記，切勿把 API 無資料當成零收益。下載後立即離線重讀並重算每個檔案 SHA256；第二個 GitHub Actions Job 從私有 Artifact 再次獨立驗證，而非再次查 FinMind。每個 run 的 QA 表標示實際 GET 數、是否 token 布林、有價量的原始交易日數、warmup 有效 bars、來源異常及待下載證券，不會洩露 token。

原 Repo 已有 OAuth 私有 Drive uploader。若 TW_VOLUME_GDRIVE_CLIENT_ID / CLIENT_SECRET / REFRESH_TOKEN 三個 Github secrets 和 TW_VOLUME_GDRIVE_FOLDER_ID variable 齊備，新增研究 workflow 會將本批 raw 及 cumulative state ZIP 上傳到 OAuth app-created 私人 Drive folder，依程式 MD5/檔案大小/父路徑核對。否則只先存私有 GitHub 14 天 Artifacts，**並不等於永久備份完成**；既有每小時監控必須在 14 天前備份各批次到個人 Drive 並再下載 SHA 比對，必要時提示重新完成 OAuth。不可公開原始 FinMind 股價、不能再散布，Free 僅非商業個人研究，後續仍應確認長期私有存放授權。

下載所有候選原始價量 ≠ 完整上市櫃普通股 PIT issuer-day 成功；正式回測前仍需所有當年存續與下市股票的官方 trading day/stock type、權益/公司行動、候選缺漏以及 500 prior bars / trailing exit 路徑。採用 STOP_REVIEW_REQUIRED，無已計算 net-R、勝率、交易績效、策略優化。正式掃描器 pattern_scanner_stage1_integrated.py、stock_scanner_integrated.yml、LINE、Kronos、憑證與既有監控排程均維持不動。
