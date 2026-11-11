# TPEx open-data rights and historical identity source matrix (2026-11-11)

**Status: NOT_VERIFIED — desk research only; no new TPEx website data requests.** This document is a source/license *triage*, not authorization to crawl `/www/zh-tw/company/deListed`, a 583-row download, or a passed historical-universe gate.

## Binding safety boundary

TPEx [website terms](https://www.tpex.org.tw/zh-tw/gtsm_disclaimer.html?l=zh-tw) §5 restrict automated tools/crawlers downloading site data without the Center's agreement or an agreed method. §7 contains reuse limits and distinguishes data licensed for the [government open-data portal](https://data.gov.tw/). **Do not treat the website's undocumented POST endpoint as licensed merely because it responds successfully.** Stop all further automated requests to that endpoint pending explicit authorization or identification of a separately licensed equivalent. Existing five-page bounded evidence is technical-only, not a license grant. Do not change or disable the already verified synthetic-only cross-run restore.

## Publicly documented alternative datasets (metadata only)

The following are individually labeled **政府資料開放授權條款－第1版**, according to their own data.gov.tw dataset pages; this statement applies **only to the particular published resource**, not other TPEx website endpoints or to a complete historical archive.

| Data.gov.tw ID | Resource and relevant fields | What it can / cannot establish |
| --- | --- | --- |
| [11369](https://data.gov.tw/dataset/11369) | 上櫃股票市場現況: 資料日期, 上櫃家數, 未成交含暫停交易家數 | Potential independent *aggregate* market-day count cross-check; **not** historical company identities or a full suspension register |
| [11395](https://data.gov.tw/dataset/11395) | 上櫃公布注意股票資訊: 公告日期, 證券代號, 證券名稱 | Dated notices may support PIT exclusions; **not** all securities, delisting dates, or complete historical notice coverage |
| [54968](https://data.gov.tw/dataset/54968) | 上櫃公司經營權/營業範圍重大變更列為變更交易公司: 出表日期, 公司代號, 變更交易開始日 | Limited event category; **not** delisting or all corporate actions |
| [17256](https://data.gov.tw/dataset/17256) | 上櫃暫停先賣後買當日沖銷交易歷史查詢 | **Not equivalent** to suspended trading: restriction concerns short-first day trading |
| [139341](https://data.gov.tw/dataset/139341) | 富櫃200指數當日成分股: 資料日期, 股票代號 | Only an index subset; **not** an all-OTC historical membership universe |

The portal metadata pages provide license labels, update frequencies and resource links; **historical retention depth, PIT availability, completeness, security-type definitions, code reuse and the actual downloadable files have not been independently validated**. In particular, a current-day resource must not be backfilled as a historical snapshot. No exact portal dataset equivalent to the 583 terminated-listing records has yet been established by this desk review. Absence from this short search is not proof none exists.

## Next verifiable action without contacting restricted website API

1. Inspect data.gov.tw metadata/resource license for a specifically named *終止上櫃* / *下櫃* historical dataset and any TPEx OpenAPI resource **separately**; record dataset ID, issuing authority, exact license, resource URL, historical dates, schema and whether the resource is a snapshot or an archive. Never infer license inheritance.
2. If an exact equivalent is found with affirmative open license, create a new research-only bounded proof: immutable raw bytes, request/collection timestamp, SHA256 ledger, limited rows, independent source comparison, STOP_REVIEW_REQUIRED by default. Verify permitted automated retrieval, attribution, rate limits and cloud retention before running.
3. Otherwise ask TPEx for written permission specifying **automated retrieval method, historical scope (including 583 rows), storage, GitHub/Google Drive retention, analysis and redistribution restrictions**. Preserve the answer as a source-specific license evidence record; until then no 583-row crawl.
4. In parallel, use only synthetic fixtures to build instrument identity intervals (market, security type, issuer identifier, listing start/end, code reuse, transfer) and event-time/PIT guards. The 265 TWSE termination records and TPEx 43-row sample remain retrospective auditing leads only.
5. A later dataset acceptance report must show covered years, distinct issuer/security counts, duplicates, missingness, transfer/code-reuse checks, official sessions and corporate-action checks, independent validation numerator/denominator, source licenses and restore proof. Six external gates remain **NOT_VERIFIED** until supported by actual evidence.

No production scanner, LINE, or Kronos changes; no bulk market download; no real-market profitability claims.

## 2026-11-12: specifically licensed current TPEx issuer snapshot experiment

The [government data portal dataset #25036](https://data.gov.tw/dataset/25036)
publishes **上櫃公司基本資料** and explicitly labels its resource
**政府資料開放授權條款－第1版 (OGD 1.0)**. Its CSV download points to
the specific official resource:

`https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv`

Portal fields relevant for research are `出表日期`, `公司代號`,
`公司名稱`, `營利事業統一編號`, `上櫃日期`; additional director/contact
columns may be present but are **excluded from the normalized output**.

A bounded, independent **one-resource** research workflow is
`.github/workflows/tw_volume_tpex_ogd_issuer.yml`. On its first merge,
it downloads only this declared publicly licensed CSV, without scanning
company profiles or paginating the separate restricted TPEx website.
It verifies complete byte SHA256, raw CSV encoding/schema, company code,
registration-ID presence and ROC/Gregorian listing-date format. It
produces a minimal code/name/registration/listing-date CSV with SHA256
and a QA manifest; original source bytes remain in a private GitHub
Artifact with 14-day retention, **not permanent archive**.

**Important evidence boundary:** a present-day issuer CSV is a
**current snapshot**. Its reported `上櫃日期` is a retrospective
attribute; it does NOT prove an earlier date's available stock universe
or the exact first trade, issuer survival, historical market transfers,
code reuse, delisted securities or data release time. The OGD license
is source-specific; it cannot be transferred to the undocumented
`/www/zh-tw/company/deListed` web API. The quality gate must return
`STOP_REVIEW_REQUIRED` when successfully fetched, with all long-range
historical/PIT/corporate-action gates unverified. The accepted rows may
be used as **current identity leads only**, never as a lookahead-free
backtest denominator.

Next priority after qualification: map existing official TWSE 265
termination records and the 43 already sampled TPEx termination
records into an independent reconciliation protocol with source-specific
rights, market listing intervals, and a missing-identifier report. Do not
retrieve the 583 TPEx web API rows without authorization.
