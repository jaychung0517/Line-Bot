# 0050 換股回測

## 結論(2026-12-08)

**效果不佳，已停用市值追蹤程式**(GitHub workflow「Daily ETF Predictor Alert」)。

| 檢查(新納入股、公告前 10 日買、抱到生效、扣成本) | 判定 | 平均超額 | 中位數 | t | 勝率 | n |
|---|---|---|---|---|---|---|
| 全樣本 2011–2026 | 有效(勉強) | +4.96% | +3.06% | 2.01 | 64% | 66 |
| 近期 2023–2026 | **無效** | −1.52% | −0.86% | −0.50 | 50% | 28 |
| 排除 2021-06 貨櫃三雄 | 不顯著 | +1.89% | +2.80% | 1.07 | 63% | 62 |

- 全樣本的獲利幾乎都來自 2017–2022,尤其 2021-06 的長榮、陽明、萬海(+61%、+59%、+94%)
- 0050 規模暴增後(2023 起),就算完美預測也沒有超額報酬
- 不用預測、看新聞才買(公告隔日開盤買到生效),近期平均 +1.35%,t = 0.46,也沒有優勢
- 納入股在生效後 5 日平均落後 0050 約 1–2.5%(利多出盡);刪除股生效後 5 日小反彈 +0.7%(扣成本後),不顯著

詳細數字見 `results/report.md`。

## 檔案

| 檔案 | 說明 |
|---|---|
| `events_raw.txt` | 歷次審核納入/刪除名單(來源：維基百科「臺灣50指數」成份股變動表),手動維護 |
| `events_taiwan50.csv` | 程式自動產生，附公告日與生效日 |
| `backtest_0050_rebalance.py` | 回測程式 |
| `results/` | `report.md`(報告)、`summary.csv`、`event_returns.csv`(逐筆) |

## 怎麼重跑

**在 GitHub 上跑(手機也可以)**

1. 打開 repo → 上方 **Actions**
2. 左邊選 **0050 換股回測**
3. 右邊按 **Run workflow** → 再按綠色 **Run workflow**
4. 等幾分鐘，點進那次執行，往下捲就是報告(Summary);結果檔在頁面最下方 Artifacts

如果要用 FinMind token 加快：repo → Settings → Secrets and variables → Actions → New repository secret,名稱 `FINMIND_TOKEN`。

**在自己的電腦或 GCP 主機上跑**

```bash
pip install pandas numpy requests
export FINMIND_TOKEN=你的token     # 可省略，但會很慢
python research_0050/backtest_0050_rebalance.py
python research_0050/backtest_0050_rebalance.py --fee-discount 0.6   # 手續費 6 折
python research_0050/backtest_0050_rebalance.py --selftest           # 假資料自我測試
```

## 新增審核結果

在 `events_raw.txt` 最後加一行，格式和上面一樣：

```
2027-03 | 代號 名稱, 代號 名稱 | 代號 名稱
```

## 要恢復追蹤程式的話

repo → Actions → 左邊選 **Daily ETF Predictor Alert** → 右上 **⋯** → **Enable workflow**。
外部的 cron-job.org 排程也記得一起停用或恢復(停用 workflow 後，它每天呼叫會失敗，不影響其他東西)。
