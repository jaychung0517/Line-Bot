# 歷史處置股與注意股（官方公告，2016-01～2026-11）

由 `python -m research_v2.gg_swing.lists` 在 GitHub Actions（workflow `gg_swing_lists`，run 47979029875）抓取並解析。

- `disposal.csv`：market, code, announce_date, start, end（處置期間起訖，含首尾）。證交所 2,197 筆、櫃買 3,238 筆。
- `attention.csv`：market, code, date（被公布注意的交易日）。共 65,948 筆。
- `manifest.json`：每個月原始回應的 SHA256（原始 JSON 在 artifact `gg-swing-lists`，不提交）。

來源：證交所 `rwd/zh/announcement/punish`、`notice`；櫃買 `www/zh-tw/bulletin/disposal`、`attention`。兩市場 2016–2026 每年都有資料。
