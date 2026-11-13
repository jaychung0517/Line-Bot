# P0 data | Three distinct open-licensed official ex-rights sources; preserve bytes first

## Original V1.2 unchanged

The owner's original [Google Drive TWSE+TPEx 2006–2026/500-bar PIT and R-based dynamic swing research specification V1.2](https://docs.google.com/document/d/1DRd2WksqtcWvkRdrBujs-cnPqXGmklIKaT3l1v3dV4Q/edit) is canonical. The immediate priority is legally licensed, **full-market including stopped-listed or stopped-OTC ordinary share issuer-day history**, dated corporate actions and realistic entitlements. This research branch does not optimize 16-code volume signals, entry EMA20/21/23, historical event horizons or any R exit variant.

Prior verified source work: private official TWSE 2026-11-12 daily all securities source, TPEx 2026-11-13 source with source-date/venue/SHA partitions; TWSE original 265 retrospective 2001–2026 delisting **events**; official TWSE OGD #31612 dividend **proposal and board/shareholder decisions** exactly 1,278 rows **only 2025/2026 fiscal years**, independent original source SHA and private Drive derived restore, but NO actual ex-/record-/payment-dates and NO 2006–2026 company action history.

## Specific licensed sources; one bounded call each

| Venue / nature | Original official Government open dataset (each OGD-v1, attribution required) | Exact corresponding public published OAS operation | Limitation |
|---|---|---|---|
| Listed TWSE **ex-rights/ex-dividend preview** | [#89748](https://data.gov.tw/dataset/89748) | `https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL` | Forecast / preview, subject to revision; includes ETFs/bond funds, not only common stocks; cash payment date/stock delivery unknown |
| OTC TPEx **ex-rights next-session reference calculation** | [#11633](https://data.gov.tw/dataset/11633) | `https://www.tpex.org.tw/openapi/v1/tpex_exright_daily` | Per official catalog, next-session ex-reference and ratio; latest empty snapshot is NOT a history without events |
| OTC TPEx **ex-rights/ex-dividend advance preview** | [#11634](https://data.gov.tw/dataset/11634) | `https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost` | Forecast / plan, not necessarily final entitlement, ordinary share identity and historical publication timing unverified |

Both [TWSE official Swagger OAS](https://openapi.twse.com.tw/) and [TPEx official Swagger OAS](https://www.tpex.org.tw/openapi/) explicitly list the exact above operations. Government [Open Data License 1.0](https://data.gov.tw/license) applies to these THREE specifically listed sources; it is **not** an unrestricted license for the market's undocumented 2006–2026 website historical price pages, expensive commercial Data E-Shop datasets, FinMind, Fugle or future adjusted series.

Only one bounded HTTPS GET per respective distinct URL, timeout 23s, original response cap 8MiB, no HTTP 403/404/429 retries, no workarounds/proxies, no listed/OTC ticker pagination. We retain the exact raw official JSON bytes under owner-private original filenames, SHA256, original collected_at UTC, OGD dataset ID/source/URL/attribution, original shape/field names, any code/date fields that can be *exactly and clearly matched*, source date min/max if parsable, and source errors if access is denied. The three datasets are **independently admitted**: a TPEx WAF 403 does not invalidate the previously verified TWSE original, and a valid no-upcoming-exrights observation is **not** evidence that old stocks never split or paid dividends.

The source field inventory is a STRICTLY exploratory **schema inventory**, not a completed economic trade ledger, and not a user-trading signal at the source date. A source date in a future event **does not** prove at what older date it was published; current 2026 retrospective original snapshots are not PIT archives for 2017–2023 entries. The source may include non-common securities such as 00/ETF/ETN, TDR and preferred; always keep source strings and `issuer_PIT_ordinary_verified=False`. No dividend earnings/cash-flow R PnL can be realized from a preview, next-day reference price or board proposal alone.

Second GitHub owner-private job restores the first-job raw original licensed bytes and verifies every source SHA, all source IDs/URLs/OGDL grants, source structural records, inventory CSV exact bytes and `STOP_REVIEW_REQUIRED` gate **without extra provider calls**. After success the owner-private GitHub Artifact must be durably backed up to existing private Google Drive `TW_Stock_Volume_Backtest` and fully downloaded again to prove ZIP bytes/SHA/CRC, because GitHub Artifacts expire after 14 days. Source types and dates with identical SHA should not inflate coverage.

## Newly qualified potential **historical** price provider — NOT yet licensed for full 20-year bulk / retention

A current public alternative worth investigating for eventual large-volume 2006–2026 daily prices is [TW Market Data (TWMD)](https://twmarketdata.com/zh-TW/docs/api/market-prices/twse-daily-price), which publicly *advertises* TWSE ~5.29 million daily rows from 2004 and 311 stopped-trading stocks, and [TPEx daily price](https://twmarketdata.com/en/docs/api/market-prices/tpex-daily-price) ~3.98 million rows from 1994. **These are PROVIDER-CLAIMED coverage measurements, not independently downloaded and source-sha verified, and not proof all 2006–2026 ordinary-stock issuer-day identities or point-in-time corporate actions are complete.**

Critical cost/rights contradiction: [TWMD public plan comparison](https://twmarketdata.com/zh-TW/pricing) explicitly says *Free* 1 month of accessible history (500 monthly API calls), Starter **USD 20/mo** 1 year, Pro **USD 100/mo** 5 years, Max **USD 200/mo** complete history, and warns TPEx historical depth is still `deferred`/survivorship-safe backtest baseline not fully publicly demonstrable. Its [Terms of Service](https://twmarketdata.com/zh-TW/legal/terms) say limited **revocable** plan-scoped use and termination ends the license; an advertised database historical coverage is NOT a free right to request, mass-mirror or preserve all price rows indefinitely in private Drive/Supabase/GitHub. Do not send paid API queries, sign up using owner identity, or archive restricted provider data until specific written retention and cost terms are verified. This is a potential exact alternative to the TWSE/TPEx paid exchange products, but do not blindly promote it as free/history complete.

Other official fee routes remain [TWSE A05 daily original all securities](https://eshop.twse.com.tw/zh/product/detail/cfec9a1470e448ec91bfde006db361e8) from 2003, [TPEx STKT1/2 daily](https://eshop.tpex.org.tw/zh/product/detail/BCDDCDFD315841EC011ED99B91DD528E) from 2015. All require exact historical period/volume, old delisted/transfer identities, reproducibility and long-term private retention licensing and total cash cost approval. Existing partial government open daily snapshots are not a substitute.

## P0 PASS conditions that remain false

- Both markets **2006–2026 or maximum legal licensed range** with >=500 historical valid daily K before event T for the as-of listed/OTC ordinary-stock universe, including later delisted/reused/merged or moved issuer IDs.
- Original PIT listed/OTC/changed-trading state, exchange trading calendars and suspensions.
- Actual company action announced_at, ex_date, record_date, pay_date and economically allocable cash & stock, rights subscriptions, capital reductions/refunds and mergers.
- After-cost actual executed R-normalized variable-holding swing PnL and truly independent sample-out testing.

**Safety boundaries:** no changes to formal `pattern_scanner_stage1_integrated.py`, `.github/workflows/stock_scanner_integrated.yml`, LINE, Kronos, user's free Fugle API secret, hourly research-monitor/two-hour readonly reports, existing OGD daily source/Drive backup schedules, private existing original artifacts, brokerage, or any automatic orders. No paid purchases or outreach on user's behalf.
