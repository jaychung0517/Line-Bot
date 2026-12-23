# 第七輪研究程式

    python3 -m pytest research_index/r7
    IDX_RAW=… IDX_US=… IDX_TX=… IDX_FX=… python3 -m research_index.r7.study7 --out OUT_DIR

- `IDX_RAW`：雲端硬碟「台股大盤研究_原始資料_20261201.zip」解開的資料夾
- `IDX_US`：雲端硬碟「美股大盤研究／raw_data／us_raw.zip」解開的 us_raw
- `IDX_TX`：GitHub jason43314-crypto/taiwan-futures-1min-ohlc 的 TXFR1 以 `txday.py` 彙總後合併的 pickle
- `IDX_FX`：GitHub datasets/exchange-rates 的美元兌台幣日資料（pandas Series pickle，索引為日期字串）

原始資料不提交 GitHub。
