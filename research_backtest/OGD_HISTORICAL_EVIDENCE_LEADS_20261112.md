# Licensed open-data leads for historical session and event evidence (2026-11-12)

**Status: SOURCE_METADATA_ONLY / NOT_VERIFIED.** This inventory is a research planning record, not proof of full historical PIT coverage, permitted automated historical bulk extraction, or valid trading results. Metadata inspected on 2026-11-12 at government open data portal. License statements are **dataset-specific**, not transferable to restricted TPEx website `/www/zh-tw/company/deListed`.

| OGD dataset | Published fields / purpose | Explicit portal license | Limitations and next check |
|---|---|---|---|
| [#48665 上櫃歷史公布暫停/恢復交易股票](https://data.gov.tw/dataset/48665) | 資料日期, 證券代號/名稱, 暫停交易日期/時間, 恢復交易日期/時間 | 政府資料開放授權條款-第1版, free | Historical **announcement** records, not a complete exchange trading-calendar or suspension census. Determine publication timestamps, completeness and resource URL before bounded one-file probe; do not assume missing entry = tradable. |
| [#11542 最近上市公司](https://data.gov.tw/dataset/11542) | 公司代號/簡稱, 申請日期, 股票上市買賣日期, etc. | 政府資料開放授權條款-第1版, free | **Recent** listed firms only, not full historical membership, delist or cross-market transfer intervals. Inspect retention and snapshot timestamp. |
| [#11586 向本公司申請上市之本國公司](https://data.gov.tw/dataset/11586) | 公司代號/簡稱, 申請/審議/股票上市買賣日期 | 政府資料開放授權條款-第1版, free | Applications may not become listed; do not infer an effective listing solely from an application. |
| [#11633 上櫃股票除權除息計算結果表](https://data.gov.tw/dataset/11633) | 除權息日期, 代號, 參考價, 權值/息值, 現金股利等 | 政府資料開放授權條款-第1版, free | Daily reference output, not guaranteed complete historical corporate-action ledger or PIT availability; separate ex-date from announcement/known-at timestamp. |
| [#11634 上櫃股票除權除息預告表](https://data.gov.tw/dataset/11634) | 除權息日期, 股票代號, 股利/配股等 | 政府資料開放授權條款-第1版, free | Announcement information may be revised; preserve observation timestamp and revision evidence. |
| [#103536 上櫃公司資本變動統計表_NEW](https://data.gov.tw/dataset/103536) | 年月, 終止上櫃家次, 增減資家次及金額 | 政府資料開放授權條款-第1版, free | Aggregate counts only, cannot reconstruct issuer-level delisting identities or PIT membership. |

## Required acceptance before use in real backtest

1. Verify exact resource URL, dataset-specific license and terms, source agency, update time, historical span, data retention and machine-readable schema. No automatic request to restricted TPEx website endpoints.
2. Bounded single-resource download **only after** rights and endpoint verified; preserve original bytes, SHA256, source URL, retrieval time, and immutable version identifier. Fail closed on missing timestamps or schema drift.
3. Cross-check suspension/entry/corporate-action records against independent source and actual market sessions. Keep issuer identity interval, code reuse and delisting evidence separate from T-day known features.
4. Require independently restorable persistence beyond 14-day Actions artifacts before bulk ingestion. No full-market expansion until six external quality gates have evidence.

**Next smallest executable task:** independently qualify OGD #48665 metadata/resource and implement a **research-only, bounded, fail-closed** parser plus synthetic tests, with no site request to TPEx restricted historical delisting endpoint. Keep production scanner, LINE, and Kronos untouched.
