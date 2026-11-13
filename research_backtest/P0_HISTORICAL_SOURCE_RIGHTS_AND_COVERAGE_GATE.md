# P0 historical market-data source rights and coverage gate (2026-11-13)

**Scope:** research-only preflight; NOT a permission grant, full-market dataset, trading result, or legal opinion. This register records source *candidates*, not completed authorization. Baseline main SHA: `ff49ab28698cd7f9b5ad4b830925c53ebb587183`. See Issue #9 for historical evidence.

## Evidence vocabulary
- **LICENSE_VERIFIED_FOR_NAMED_OPEN_DATASET**: only when the exact resource's official license/terms and permitted uses are archived with retrieval date; never inherited by a neighboring API.
- **TECHNICALLY_PROBED_ONLY**: a small earlier request succeeded; no bulk/retention rights inferred.
- **RIGHTS_NOT_VERIFIED**: no sufficiently specific permission for proposed automation, original-byte retention, backup, and reproducible processing.
- **COVERAGE_NOT_VERIFIED**: no year × venue × issuer-status denominator or independent official date reconciliation.
- **STOP_REVIEW_REQUIRED**: never dispatch multi-year/all-market collection while any indispensable rights or PIT gate is unresolved.

## Candidate source inventory (no new requests made for this register)

| Source / precise discovery URL | Market / data | Evidence available | Missing for 2017–2026 research | Bulk original-byte acquisition / private long-term retention |
|---|---|---|---|---|
| Government open data #11549 https://data.gov.tw/dataset/11549 | TWSE daily listed snapshot candidate | Government dataset discovery; license text https://data.gov.tw/license | Historical day-by-day coverage, delisted inclusion, security-type PIT, daily version history, actual resource license/date | **NOT_VERIFIED** for 10-year harvesting; verify exact resource and terms |
| Government open data #11370 https://data.gov.tw/dataset/11370 | TPEx daily snapshot candidate | Government dataset discovery | Same, including TPEx venue sessions and 5/6-character instrument classification | **NOT_VERIFIED** for 10-year harvesting |
| Government open data #11543 https://data.gov.tw/dataset/11543 | TWSE delisted list candidate | Discovery; earlier independent TWSE termination evidence 265 records | Complete listing start/end, issuer identity, historic eligibility, transfers, code reuse | Named-resource license needs preserved; not full PIT |
| Government open data #18419 https://data.gov.tw/dataset/18419 | TWSE current company snapshot | 1,099 rows; 8 placeholder tax IDs treated as missing | Delisted population, history of issuer identity and listing intervals | Named open snapshot only, not historical mirror |
| Government open data #25036 https://data.gov.tw/dataset/25036 | TPEx current company snapshot | 897 rows; SHA-pinned snapshot | Former issuers, transfer intervals, reused codes | Named open snapshot only |
| Government open data #48665 https://data.gov.tw/dataset/48665 | TPEx halt/resume publication | 362 rows confined to ROC 115 (2026), only 15 distinct four-digit code candidates | Older years, release timestamps, legal venue sessions, instrument type | Named snapshot only |
| Government open data #11633 https://data.gov.tw/dataset/11633 | TPEx ex-dividend candidate | Discovery only | Original as-of announcement/event/share-cash mechanics, complete historic coverage | **NOT_VERIFIED** |
| FSC #103536 https://stat.fsc.gov.tw/api/v1/public/datasets/103536/export | Monthly capital change statistics | 2026-04 and 2026-05 only; missing termination is unknown, not zero | Issuer-level historical start/end, older years | Not a PIT registry |
| TPEx company/deListed https://www.tpex.org.tw/www/zh-tw/company/deListed | Historic termination records | Previous 43 nonrandom samples / 583 table count | Licensed full-history permission, PIT identity and start dates | **STOP**: TPEx site terms restrict unapproved automated downloads; no further automated paging |
| TWSE data products https://wwwc.twse.com.tw/zh/products/information/qa.html | Licensed historical vendor/product candidate | Official product information | Written quote/permission, permitted years, data retention and backups | **RIGHTS_NOT_VERIFIED** |
| TPEx posttrade product https://www.tpex.org.tw/zh-tw/service/data/product/post.html | Licensed historic OTC product candidate | Official product information | Product coverage, pricing, retention/automated ingestion consent | **RIGHTS_NOT_VERIFIED** |
| Fugle https://developer.fugle.tw/docs/data/http-api/historical/candles/ ; https://developer.fugle.tw/docs/pricing/ | Per-symbol historical daily bars | Owner-authorized single 2330, 160 unadjusted bars; basic plan, one request | Universe-wide rights, original-byte persistence, 2017–2026 PIT, corporate actions, venue/calendar proof | **Do not generalize** single-request consent |
| FinMind https://finmind.github.io/Pricing/ | Free noncommercial source candidate | Prior retrospective 16 source-code episodes | Bulk retention and redistribution permission, full universe and venue PIT | **RIGHTS_NOT_VERIFIED** for mass mirroring |

## P0 acceptance contract before first expanded collection

1. For **each** source, pin official dataset/resource identifier, dated license or signed authorization, attribution, permitted noncommercial use, machine access rate, maximum requests/bytes, cost, retention/backup permission, revocation rules and responsible contact. An API quota is **not** a license. Unknown means **STOP**.
2. Build a dated issuer/security/venue identity ledger, including ordinary-equity classification, IPO/listing/delisting/transfer/merger, code reuse, delisted issuers, and as-of availability. Require explicit source for each interval; do not backfill present snapshots into past membership.
3. Define per-year × TWSE/TPEx × active/delisted/suspended denominator and numerator; compare independent official trading sessions including disputed Saturdays, no-trade days, official OHLCV and share/lot units. Unknown denominator is **NOT_VERIFIED**, never 100%.
4. Archive immutable original bytes + retrieval timestamp + source URL + terms version + SHA256 manifest and restore-tested durable copy **only if the named source grants retention**. GitHub 14-day artifacts and a synthetic restore are insufficient.
5. Original ex-dividend, split, capital reduction, rights, merger and cash/share ledger must distinguish what was known at T−1 from ex-post revised adjusted bars. Do not derive pre-T formations from future-adjusted price.
6. First expansion: one explicitly licensed small fixed date/issuer slice, request budget and fail-closed checkpoint; validate independent coverage and replay before multi-year, then full market. Keep all six external quality gates **NOT_VERIFIED** until evidence is attached.

## Next executable work
**P0.1 rights decision packet**, not another 16-episode ranking: record the exact downloadable resource IDs, terms and publication dates for #11549 and #11370 (plus official TWSE/TPEx paid-product contact/conditions), and determine whether either permits historical *bulk* collection plus private long-term raw backup. If unavailable, log the precise missing permission and seek owner approval/contact rather than dispatching a crawler. In parallel, offline synthetic tests may verify PIT interval overlaps, ticker reuse and coverage denominator math without provider calls.

**Safety:** No data-provider HTTP performed by this document; no production, LINE, Kronos, secrets, or existing workflows changed.
