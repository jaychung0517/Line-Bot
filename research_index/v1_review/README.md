# V1 獨立審查程式

    python3 -m research_index.fetch --out $V1R_DATA/raw --end 2026-12-22
    python3 research_index/v1_review/fetch_twse90.py $V1R_DATA      # 證交所 1990–1998 收盤
    V1R_DATA=資料夾 research_index/v1_review/run_checks.sh 交接檔.md 輸出資料夾

- `$V1R_DATA/intl/y_<代號>.json`：Yahoo chart API 日線（KOSPI N225 HSI STI SENSEX ASX SPX NDX SOX DAX FTSE CAC BVSP TWII T0050 T631）。
- `mysig.py` 只依規則文字重寫；`eng.py` 逐日引擎；`vec.py` 多情境引擎（兩者差異 < 1e-15）。
- 報告：`research_index/reports/index_v1_review_20261223.md`。原始資料不提交。
