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

## Implemented follow-up: OGD #48665 official file qualification

The government portal's **specific CSV resource link** for
[上櫃歷史公布暫停/恢復交易股票](https://data.gov.tw/dataset/48665)
is precisely:

`https://www.tpex.org.tw/web/stock/aftertrading/spendi/sprc_result.php?l=zh-tw&o=data`

This is **not** the separately restricted historical terminated-listings
`/www/zh-tw/company/deListed` endpoint. The portal explicitly indicates
**政府資料開放授權條款－第1版** for dataset 48665. The portal also
documents an official OAS operation `GET /tpex_spendi_history` at
[TPEx OpenAPI](https://www.tpex.org.tw/openapi/), but this experiment
requests **only the exact portal-linked CSV URL**, never an invented
OAS base URL or wider web query. Endpoint 403/404 or any schema changes
must remain genuine `STOP_ERROR` and not be interpreted as zero halts.

The isolated research-only workflow
`.github/workflows/tw_volume_ogd_tpex_halts.yml`
runs once after merging its own code. It performs exactly **one resource
GET**, 20-second timeout, 8-MiB maximum bytes, at most five retries on
transient network failures and HTTP 408/429/500/502/503/504/520–524
(including 522), with bounded exponential pauses. It rejects unexpected
redirects, 4xx auth/parameter errors and HTML/JSON masquerading as CSV.
Both UTF-8 BOM and legacy CP950 are explicitly decoded.

Raw CSV bytes, retrieved-at UTC, SHA256, normalized rows and a quality
manifest are preserved for 14 days. The independent gate re-parses the
raw file, checks byte sizes and both SHA256s, and only accepts the
publication/announcement date plus *observed* halt/resumption date/time
fields as historical **source evidence**. Time-of-day strings remain
uninterpreted until venue trading-hour and notice-publication semantics
are verified. A valid dataset intentionally produces
`STOP_REVIEW_REQUIRED`: an announcement dataset is **not** a complete
census of nontradable sessions, nor proof that each announcement was
available to the trading model at date/time T. An absent announcement
must never automatically imply a valid simulated fill.

No market-wide price history, return backtest, trade execution,
brokerage APIs, production scanner, LINE, Kronos or unlicensed TPEx
delisting web endpoints are altered.

## 2026-11-12 actual government CSV — fixed ROC representation

After [run #43132536751](https://github.com/jaychung0517/Line-Bot/actions/runs/43132536751)
the official *single* OGD #48665 CSV was successfully retrieved
on the first attempt and source+normalized SHA256 preserved
([artifact #13905582797](https://github.com/jaychung0517/Line-Bot/actions/runs/43132536751/artifacts/13905582797)).
**362 source rows** were present, but the initial date parser
misclassified all 362 because the official fields are:

- `資料日期="115"` = **ROC YEAR 115 (2026), not an exact announcement date**.
- `暫停交易日期="1150618"`, `恢復交易日期="1150622"` are
  **7-digit compact ROC dates**.
- `暫停交易時間="080000"` and corresponding resume times are
  raw HHMMSS strings. They are **not yet interpreted as verified
  market-hours availability**.
- The 362 rows have 181 suspend-only and 181 resume-only source
  observations, with 181 codes appearing twice in the
  original file; this does **not** automatically prove 181 complete,
  PIT-available or executable halt intervals.
- The data includes ordinary-format 4-digit codes but also 5/6-digit
  instruments and alphanumeric suffixes (e.g. `72597U`);
  consequently these are **not 362 ordinary-stock announcements**.
- The actual source `資料日期` field is **115 on every row**.
  Despite its title containing 「歷史」, this retrieved CSV shows
  **only 2026**, not a proven 2010–2026 historical suspension database.

The follow-up decoder now separates an observed ROC record year
from an exact publication date, supports compact ROC dates, accepts
non-equity code strings *only as source observations*, independently
counts non-four-digit codes, and leaves all ordinary-equity, PIT,
historical census, and tradability gates **NOT_VERIFIED**.
Incorrect or unknown dates/code types must fail closed instead of
inventing empty or nonexistent market sessions. Do not construct
historical strategy fill rules from this CSV alone.

The previous archive remains immutable evidence of the source at
retrieval time, but its **normalized date columns are superseded**.
A verified fresh normalized Artifact is required before any further
research join.
