# 即時繪圖題庫（V2）｜部署與切換說明

## 這是什麼

原本的題庫是預先畫好的 PNG（每題盲看＋複盤約 0.36 MB），存在 Supabase 私有 Storage。
案例一多（成功、失敗、混淆、模擬測試合計數萬題）就會超過免費 1 GB 容量。

即時繪圖改成只存「案例包」：每題 T−80～T+40 的正規化 K 線資料與結果（不含任何圖片），
App 在伺服器端按需畫圖，版面與原本 GPT 圖庫 v2 相同（1600×900、T 收盤 = 100、EMA5/10/20/23/60）。

| | 預存 PNG | 即時繪圖 |
|---|---|---|
| 200 題 | 約 72 MB | **約 1.4 MB** |
| 全部 13,950 題成功案例 | 約 5 GB | 約 91 MB（11 個年份檔） |

## 速度（本機實測，200 題案例包）

- 繪圖：盲看圖約 0.2 秒、複盤圖約 0.5 秒。
- App 在你看盲看圖時，已在伺服器背景先畫好「這題的複盤圖」與「下一題的盲看圖」；
  實測點「揭露複盤圖」或「下一題」後約 0.5～1.1 秒畫面就緒，圖片皆由快取取出（0 ms）。
- 複盤圖只在伺服器快取，按「揭露」之前不會送到瀏覽器。

## 題目定義（V2 第一版：只有成功案例）

- 母體：V2 資料驗收通過的流動性爆量紅 K（前 5 日均量 ≥100 萬股，T−80～T+40 無問題資料）。
- 進場：T+1 開盤；開盤高於 T 收盤 1% 以上不進場（沿用 V1.3）。
- 結構停損（沿用 V1.3 `v13_year1_dynamic_replay.py` 參數）：近 30 根內左右各 2 根確認的 swing low；
  沒有就用前 20 根最低點；創高且距離 > 2.5 ATR14 時改用 T 日低點；R0 須介於 0.25～4 ATR。
- 成功：T+1～T+40 內先碰到「進場價 + 2R」，之前沒有觸及停損（同一天兩者都碰到視為先停損）。
- 複盤圖右側：E0～E3 × EMA5/EMA10 八種出場的實際淨 R（直接呼叫 V1.3 出場程式），另列 R0、達 2R 天數、
  停損前最高 R、T+5/20/40 報酬。
- 同一檔股票的題目至少相隔 20 個交易日。價格依證交所／櫃買官方除權息、減資資料還原。

## 切換步驟（只需做一次）

1. **上傳案例包**：Supabase → Storage → `kline-gallery-private` bucket → 資料夾 `live` →
   上傳所有案例包（例如 `success-reach-2R-v1_2016.zip`～`_2026.zip`）。bucket 保持 Private。
   App 會讀取 `live` 資料夾內所有 `.zip` 並合併，同一題出現在多個檔案時只保留一次。
   Supabase 免費方案單檔上限 50 MB，所以完整題庫依年份拆成 11 個檔（各約 3～11 MB）。
2. **Streamlit Secrets** 新增一行：
   ```toml
   TRAINER_GALLERY_SOURCE = "live"
   ```
   （只想用單一檔案時可加 `TRAINER_LIVE_PACK_OBJECT = "live/檔名.zip"`；資料夾名稱可用
   `TRAINER_LIVE_PACK_PREFIX` 修改，預設 `live`。）
   題庫只在 App 啟動或按「更新題庫」時下載，不會每小時重抓，以節省 Supabase 流量。
3. **部署程式**：App 需使用含本功能的程式版本（`training_app/live_gallery.py`、`kline_render.py`、
   `fonts/` 與更新後的 `requirements.txt`）。圖上的中文使用隨程式附帶的精簡 Noto Sans CJK TC 字型
   （`training_app/fonts/`，SIL OFL 授權，約 300 KB），雲端不需安裝系統字型。
   修改 `kline_render.py` 的中文文字後，要重跑 `fonts/make_subset.py` 重新產生字型（測試會檢查缺字）。
4. 重新整理 App，進度列會顯示「即時繪圖題庫（V2）」。

## 切回原本圖庫

刪除 Secrets 裡的 `TRAINER_GALLERY_SOURCE`（或改成空字串），App 立即回到原本 Supabase PNG 圖庫，
原有 326 題、收藏與進度都還在。案例包讀取失敗時，App 也會顯示警告並自動改用原本圖庫。

## 收藏與進度

- 新題庫使用固定的題庫系列識別碼（`success-reach-2R-v1`），題號由「股票代碼＋T 日」決定。
  之後案例包擴充成全部題目時，已收藏的題目仍對得上，不會遺失。
- 舊 326 題的收藏與進度留在資料庫中，切回原本圖庫即可看到；兩邊不會互相覆蓋。

## 重新產生案例包（研究端）

```bash
python -m research_v2.labels --data V2DATA --events events.parquet --out labels_all.parquet
python -m research_v2.live_pack --data V2DATA --labels labels_all.parquet --out live_dir --n 0 --split-by-year
python -m research_v2.gallery --pack live_pack_v1.zip --out samples --n 2   # 輸出 PNG 樣張檢查
```

`--n 0` 代表全部成功案例。案例包含有原始行情衍生資料，只放私有 Storage，不提交到 GitHub。
