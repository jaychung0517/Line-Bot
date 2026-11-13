# P0｜V1.2 canonical research specification → licensed TWSE/TPEx marketwide daily source inventory

**Canonical owner Google Drive original:**
[台股全市場爆量前型態與短線交易大型回測｜研究規格 V1.2（2026-11-09，草案）](https://docs.google.com/document/d/1DRd2WksqtcWvkRdrBujs-cnPqXGmklIKaT3l1v3dV4Q/edit).

This Google Doc was READ, not edited. Future studies MUST follow its as-of distinctions, initial structural-risk R and conditional dynamic swing exit, rather than replace swing trades with fixed T+1/3/5 liquidation.

## Recovered V1.2 decisions / research priorities

- FULL TWSE + TPEx historical ordinary-share issuer universe incl delisted/transferred and old/reused stock codes; ideal **2006–2026 (20 years)**, minimum actual data window set by legally obtainable complete history. Require **500 valid observed daily bars before signal T** (with at least adequate 20/60/240 lookbacks). Do not fill a halt/nontrading day as a valid zero-volume bar.
- T-1 confirms pre-volume price structures; T CLOSE confirms original red-K and observed volume ratio to prior day, 5 and 60 valid prior daily shares; cannot buy the same T close with a T-close signal. T+1 earliest actual postclose entry, conditional on feasible price/limits and trading status. Intraday projected-volume signals are distinct and need historical intraday as-of datasets.
- Pattern universe includes P01 low base, P02 Spring, P03 FVG, P04 20d/52wk/observable alltime high, P05 breakout, P06 support/resistance flip, P07 volatility compression, P08 trend pullback, plus new structural/sequence features. Test interactions with broad regime, sector strength, volatility, liquidity and **MONTH-LINE neighborhood** (EMA20/EMA21/EMA23 etc, not hardcoded EMA21) without in-sample optimizing a convenient winner.
- **Initial structural risk** per executed share `R0 = executed_entry - initial_structural_stop > 0`, not a uniform 3% stop. The base normalized outcome is `realized_net_R = actual net economic PnL (corporate entitlement cash/shares, brokerage fees/tax/slippage) / (initial shares × R0)`, plus a separately disclosed all-in initial cost-risk denominator. Initial stop is known BEFORE entry. If actual gap below stop, losses may exceed -1R; do not truncate.
- **Variable-length swing exit**: conditional T0 (third HOLDING trading day close no net gain), T1 (<0.5R), T2 (<1R) plus no-time-stop control; if a winner progresses, hold until a structure/trailing/momentum-reversal exit. X1 previous low, X2 confirmed swing low, X3 EMA10/20 defense, X4 2 lower closes, X5 MFE close giveback 25/40/50%, etc, S0–S5 defensive stop protection, never same-bar lookahead. T+1/3/5/10 are price-event landmarks, NOT forced liquidation dates.
- Start with canonical V1.2 data warehouse tables: security_master, daily_bars_raw, corporate_actions (announced/ex/record/payment), market_regime, features_asof, volume_events, pattern_labels, trade_fills, trade_ledger, experiment_runs, metrics. Raw original source prices and price geometry / local-as-of corporate adjustments / economic rights ledger are distinct layers. Long term historical security identity requires PIT listing and delisting, official exchange sessions incl Saturdays, rights and timestamped source provenance/sha. Eventually analysis must be truly out-of-sample with period purge/embargo and clustering by symbol/date; provisional pattern acceptance >=300 de-clustered events, >=50 stocks, >=8 years and confidence intervals, not a fixed success guarantee. Capital baseline ~NT$300k, long cash or odd lots, <=5 holdings, <=20% each, <=100% total, never automatic orders.

## This stage is bounded legal DATA INGEST, not the full 20-year backfill

Two exactly named **official public OpenAPI endpoints corresponding to independently licensed government portal datasets**:
1. TWSE [government dataset #11549](https://data.gov.tw/dataset/11549), [official full listed most recent day JSON OpenAPI](https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL) (and official [OpenAPI spec](https://openapi.twse.com.tw/v1/swagger.json)).
2. TPEx [government dataset #11370](https://data.gov.tw/dataset/11370) (resource includes *all securities*, including ETFs/ETNs; NOT confirmed ordinary stock only), official documented [TPEx OpenAPI tpex_mainboard_quotes](https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes) via the dataset's linked [OAS documentation](https://www.tpex.org.tw/openapi/). Note portal's distinct directly linked CSV `/web/stock/aftertrading/DAILY_CLOSE_quotes/stk_quote_result.php?l=zh-tw&o=data` sometimes returns HTTP 403; this workflow does NOT circumvent 403 or crawl that website endpoint. If the OAS JSON itself is 403, record failure as `SOURCE_REQUEST_FAILED` (no invented rows, no repeated unauthorized calls). Validate that the OAS field semantics and underlying portal resource correspond before claiming exact identical dataset content.

**License:** Both explicitly indicate [政府資料開放授權條款第1版](https://data.gov.tw/license); it grants permitted licensed datasets reproduction and derivatives for any purpose *with explicit attribution*, but is NOT automatic permission for *other* website endpoints, all years of historic backfill, third-party FinMind/Fugle raw sources, or bypassing access restrictions. Metadata and provider attribution are retained in every manifest. We do not retrieve unpublished or secret information.

**Bounded scope:** Exactly one successful original HTTPS GET per market, fixed public URLs, max 2 attempts only if transient network or 408/429/5xx (no retry on 403/404/401), 22s timeout, 9MiB limit, 1.5s venue separation, no symbol/date pagination, no rate-abusive bulk access or schedule. Latest snapshot may lag market close and reflect last prior session. The output is **NOT** a backfill from 2006 or 2017. It preserves the ORIGINAL official JSON bytes and SHA256, collection UTC, provider, exact source URL, full-snapshot source record count and date, valid priced rows vs missing/no trade, and private QA manifest. It does not throw away ETFs/ETNs or interpret today's codes as an old PIT ordinary-share master. If TPEx blocking or schema drift occurs, an independently verified **partial** snapshot is still better than fabricated complete coverage.

## Validation/retention/stop decisions

The dedicated isolated research workflow has a GitHub Actions **on-main one-time push** trigger for these four new P0 paths, plus explicit manual dispatch; **no recurring cron and no free Fugle or TPEx undocumented website requests**. Job1 runs all offline research regressions, makes at most the 2 official OpenAPI public licensed GET requests and uploads the original source JSON + manifest + STOP_REVIEW_REQUIRED private GitHub Artifact for 14 days. Job2 restores exactly that privately downloaded aggregate/original source, re-parses and checks SHA256/date/field/trading-volume QA with zero new vendor GETs. External quality gate stays STOP_REVIEW_REQUIRED regardless of successful latest-market snapshot.

The resulting private artifact MUST be copied to owner-private Google Drive research folder `TW_Stock_Volume_Backtest` and *independently downloaded for full archive SHA check*, preferably within current interactive run. GitHub Actions 14-day Artifacts alone are not durable history. NO raw OGD original bytes in public repository, issue or analysis output. Independently verified Drive retention only proves current snapshot, not any previous historic day backfill.

## Critical outstanding P0 ledger

| P0 requirement | Observed status on entry |
|---|---|
| V1.2 as canonical frozen research specification | SOURCE_DOCUMENT_READ, no rewrite |
| Exact OGD dataset-specific daily license and attribution | DOCUMENTED for #11549 / #11370 |
| Latest TWSE/TPEx all-security source-day snapshots | This one-shot workflow validates each, subject to HTTP/schema |
| Complete dated 2006–2026 TWSE+TPEx ordinary-share OHLCV | NOT_VERIFIED; latest-day snapshots alone cannot supply it |
| Histories before 2010 TWSE per-symbol available via other licensed source | NOT_VERIFIED; official per-stock table starts Jan2010 |
| 500-bar warmup per historical issuer and extended future trade episode | NOT_VERIFIED |
| Delisted, transferred, re-used ticker and stable issuer PIT registry | NOT_VERIFIED; #18419 and #25036 are CURRENT company snapshots only |
| Official historical exchange calendars, special Saturdays and suspensions | NOT_VERIFIED |
| Company cash/stock dividends, capital reduction, mergers, actual as-of rights | NOT_VERIFIED |
| Index / sector price conditions, broad market regime / EMA neighborhood | NOT_VERIFIED |
| Rights for automated MULTIYEAR historical raw snapshots and long-term backups | Needs source-by-source approval/evidence, NOT_VERIFIED |
| R-based swing backtest after-cost executable OOS edge | NOT_TESTED; never infer from naive T+5 gross sample |

Next follow-up: list precise official historically archived data products/backfill licenses and retention prices, and find an independently documented PIT issuer/delist/corporate-action source with effective and publication dates. Only then automate approved historical backfill in bounded, resumable, SHA-versioned date or issuer batches, with private Drive persistent checkpoint before rerunning; no more tuning prior 16-stock research cohort during P0.

**Protected:** production scanner `pattern_scanner_stage1_integrated.py`, `.github/workflows/stock_scanner_integrated.yml`, LINE, Kronos, user's free Fugle key, monitoring schedule and trading credentials untouched.

## Continuity note after owner-authorized P0 run #43388057296

The first actual bounded two-venue original-data collector delivered a **SOURCE DATE 2026-11-12** latest trading day (not 2026-11-13) despite collection UTC 2026-11-13 around 07:45Z:
- TWSE 1,389 full snapshot all-security rows, 1,378 original OHLCV/share/value positive rows; 11 nonpriced.
- TPEx 1,020 full snapshot all-security rows, 992 original OHLCV/share/value positive rows; 28 nonpriced.
- Both source original bytes independently verified in two separate GitHub jobs. Four-file ZIP 119,787 bytes SHA256 `8fda969640a181d02895e2274c15bc2a7747a60d53bac1be638a290c740b24bc` (source raw JSON x2, manifest and gate). Uploaded to owner-private [Drive backup](https://drive.google.com/file/d/1tLJuRg37spDsSBV3SNi4Xfk-039QvIy-/view) and independently re-downloaded exact bytes. This is ONE LEGAL SNAPSHOT, not valid 2006–2026 historical PIT coverage.

**New continuity decision:** schedule one restricted official open-data latest source snapshot at 03:30 UTC each Tuesday–Saturday (11:30 Taiwan), one GET per market and up to one transient retry, no all-history loop. GitHub native schedule may drift. A resulting source date can be stale or duplicate; don't treat it as an additional trading day, and preserve a unique source-day SHA/version if it changes after publication. GitHub artifacts expire at 14 days; separately controlled owner-private Drive archive and independent restore must happen for each verified NEW source-day. This scheduling alone does NOT make the time series durable; the separate archive check must report failures and not delete prior versions.

**Vendor historical product paths verified as leads ONLY (never buy without user permission):**
- Official TWSE [Data E-Shop 每日收盤行情](https://eshop.twse.com.tw/zh/product/detail/cfec9a1470e448ec91bfde006db361e8) lists from 2003-12-01, A05 daily original all-security price/share/transaction/turnover + status data, **internal-use NT$1,000/month and external NT$1,500/month advertised**, historical single order up to 5 years. The actual total historic multi-year archive quote, custom PIT identity/action coverage, use/long-term private Drive backup rights must be checked before ordering.
- Official TPEx [Data E-Shop 上櫃股票基本資料](https://eshop.tpex.org.tw/zh/product/detail/BCDDCDFD315841EC011ED99B91DD528E) lists STKT1QUOTESN/STKT2QUOTESN daily original OTC security quote files **from 2015-11-16**, plus T48 original ex/rights/list/delist file from 2011-11-30, internal-use price NT$1,000/month advertised and *historical month* ordering. Does not establish 2006–2015 full OTC historic OHLCV or delisted PIT issuer IDs; require precise licensing and total cost quote.
- The two current latest government OGD v1 datasets do not license the Data E-Shop proprietary 20-year backfill; keep source-specific legal admission flags separate.

Both datasets are all-security current snapshots; none classifies all 2,409 observed rows as ordinary common shares, and none restores 500 historical bars or delisted survival denominator. `STOP_REVIEW_REQUIRED` remains mandatory.

## P0 daily source-bucket normalization — retaining the missing/unknown record evidence

The owner-private official OGD snapshot **source trade date 2026-11-12** was verified exactly from 4-member raw GitHub ZIP run #43388057296, original government dataset IDs #11549 TWSE/#11370 TPEx, raw SHA and OGD-v1 attribution. Actual rows: **TWSE 1,389 / 1,378 priced / 11 without usable price** and **TPEx 1,020 / 992 priced / 28 without usable price**, i.e. 2,409 original market-security rows / 2,370 price-valid / **39 unpriced or quality-exception rows**. Some TWSE cases even report nonzero shares but blank O/H/L/C (e.g. source code 1538 on 2026-11-12), so do **NOT** discard these observations, replace source-missing prices with zero, or assert these stocks were halted/delisted/not open. TPEx `----` price and 0 volume might mean no execution, not a legally verified halt. The raw provider bytes remain unchanged and immutable.

**Derived source-day storage layout (new, deterministic, private):**
`normalized/date=YYYY-MM-DD/market=TWSE/source_sha256=<first16rawSHA>/daily_bars_raw.csv`
and corresponding `market=TPEX`, plus a derived `normalized/manifest.json` (full original SHA, exact venue URL, dataset ID/OGD license attribution, source UTC, file sha, source-day counts, invalid-row counts and security-code-shape candidates) and `normalized/quality_gate.json` (STOP_REVIEW_REQUIRED). This is *partitioned CSV compatible with later Parquet/PostgreSQL import*, not yet a cloud analytical database, no claim about continuity before the observed source day, and does not store secrets. The original source ZIP, normalized CSV, manifest, and QA gate are archived in the same owner-private GitHub artifact, then to Drive as a revised version of the same source date with verified bytes.

**Normalization contract**:
- Original O/H/L/C raw source strings become exact Decimal text, source share volume (no lot conversion) and transaction amount (TWD) are preserved; original source quality checks and original file SHA must match before any derived row appears.
- Keep **every** original all-security source row including nonpriced records. `PRICED_VALID`, `UNPRICED_OR_UNKNOWN`, and `SOURCE_DATA_EXCEPTION` are distinct; source-blank/zero/invalid is *unknown trading state*, never certified suspension. Include source day, venue, exact original source code incl leading zeros, name and source raw SHA per derived observation.
- As-of ordinary-share status and issuer continuity are ALWAYS `NOT_VERIFIED`. Exactly-four-digit source code is a **shape candidate only**, not evidence of actual common stock or stable issuer ID: ETFs/ETNs/other instruments and historic code reuse remain unclassified. No `security_master` PIT member is automatically manufactured from these current snapshots.
- Use one source-date and original source SHA per-market partition so original provider corrections become **new immutable revisions** rather than overwrite old prices. A snapshot's source day may lag collection day; same source date and same SHA is no-op for daily coverage. Do not silently create empty calendar sessions for holidays or typhoon closure.
- Normalized CSVs sort records deterministically by original source code, and two jobs independently recalculate all outputs from owner-private original public-licensed source JSON bytes with no additional market-provider HTTP. Source/normalization schema drift, invalid hash, mixed venue dates, missing market or quantity mismatch fail closed, while retaining raw first-job original evidence when possible.
- External data-quality gates remain NOT_VERIFIED for the full **2006–2026** PIT listed/delisted ordinary-stock issuer-day and 500-bar warmup, corporate event announcements/ex-date/pay-date and economic entitlements, official market session and individual suspension calendar, licensed historic backfill, adjusted R-based swing returns or full all-market after-cost OOS study.

**Acquisition next stage:** continue licensed forward snapshots (schedule established) and separate verified historical backfill negotiations for official TWSE A05 (published since Dec 2003) and TPEx STKT1/STKT2 (since Nov 2015), with contract/licence scope, historic membership including all delisted, original release timestamps, corporate action coverage and long-term private Google Drive retention verified before paid order or automated historic extraction.
