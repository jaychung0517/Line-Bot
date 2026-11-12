# General historical issuer/day execution evidence model (registered 2026-11-12)

THIS IS RESEARCH ONLY. The 16-code historical exit-issuer sample is NOT a complete 2006-2025 TWSE/TPEx ordinary-share PIT population, nor an adjusted strategy trading simulation, nor proof of profitability.

## Original immutable private sources and no new market HTTP
- Original code 6149 three T/T+1 historical 2008 daily TPEx source archive, GitHub Artifact #13951005900, ZIP SHA256 b075a8d6c4a56cdc32fd57c0777b23d844839ff88517b19931162018139434d1.
- Original code 6149 six September 2008 TPEx historical CHTM statuses, Artifact #13948122555, SHA256 079c5cc498099874e1e3df0acd29fbc7d30d5e56c8a18117a72d5d3ef20cd2c4.
- Original code 6149 six issuer-month TPEx price response and actual website page, Artifact #13948225663, SHA256 5b54edfb728f4f8e8fa71e68d9519e64667848103e5e2aa3693b08afaee2d6cd.
- Original code 8053 six day status source responses and five single-code TPEx monthly price replies, Artifact #13955731382, SHA256 636e2d776bc216b2e26ae8ba2c38aa23215e1052a7f00af14df6a7d9211d376a.

All four GitHub Artifacts are PRIVATE owner-sourced, archived earlier, and already independently byte/SHA/CRC verified. The existing research replayers reverify the outer SHA/actual original TPEx response body and reproduce date-specific status rows; the new research uses them, no new TPEx, FinMind, other market/paid provider HTTP. Original FinMind Free data remains PRIVATE NONCOMMERCIAL.

## Frozen general point-in-time and original-source tradeability rules

Classify each stock/issuer AND exact source date with INDEPENDENT dimensions: (1) original venue exchange session OPEN/CLOSED/UNKNOWN, (2) issuer special mode STOPPED / PERIODIC / ALTERED / independently verified NORMAL / UNKNOWN (no issuer row in a SPECIAL-STATUS table is UNKNOWN, NOT NORMAL), (3) actual official stock-day OPEN+CLOSE PRICED / ISSUER QUOTE ROW but no price / NO ISSUER QUOTE ROW / UNKNOWN, (4) issuer legal ordinary-share PIT and venue as-of validity, (5) original source publication timestamp no later than the attempted decision/limit order (timezone-aware), (6) historical auction timing, queue, limit price, prepayment, deliverable cash/share and settlement sufficient to validate orders. All original 18 stock/day source snapshots have venue session UNKNOWN, actual historic T-close timestamp UNKNOWN, issuer legal PIT UNKNOWN and exact order fill UNKNOWN.

Rules (fail closed):
- Confirmed dated venue CLOSED -> DENY for that date only. Explicit stop flag -> DENY that exact issuer/date, NOT inferred earlier/later absent rows.
- No valid official quoted open and close (even if provider positive reported volume/money or original TPEx reports 1 THOUSAND shares) -> REVIEW no valid priced execution; periodic mode stays separately preserved, and no price/zero return is imputed. A missing per-stock quote is NOT proven halt or holiday.
- Date-specific PERIODIC with quoted price -> REVIEW special auction/queue; ALTERED -> REVIEW prepayment/specific conditions; a price alone never proves standard opening fill.
- No issuer code row in TPEx exceptional-status table -> UNKNOWN, NEVER NORMAL; even if actual stock OHLCV priced. No auto PASS.
- A wholly independently verified NORMAL/OPEN/ordinary-PIT/price source/publication time/cash&order-price-limit synthetic case is ONLY a candidate for separate order book simulation and is NEVER claimed an executed order or profit.
- If issuer status is dated T+1, do NOT use at T close as a predictive signal feature. Exact timezone-aware source publication timestamp must be <= historical T decision cutoff AND status issuer/day must be <= T for any bitemporal T feature; original 18 statuses were queried retrospectively, their release timestamps NOT verified, so none can be asserted T-known.
- Unsupported/missing data -> REVIEW or error; never invent a fill, price, normal session or status effective starting date.

## Predefined exact source cases
Code 6149 (12 date snapshots): 6 original Apr/May/Jun T/T+1 signal and subsequent source days with real price, but no 6149 special-status row => 6 UNKNOWN REVIEW; Sep08/09/10 real quoted price and explicit 30min PERIODIC => 3 REVIEW; Sep11/12 no 6149 row and no official issuer daily price quote => 2 REVIEW_NO_PRICE; Sep15 explicit original TPEx STOPPED => 1 DENY only on that date. First stop effective DAY is NOT verified.
Code 8053 (6 date snapshots): 2012-10-17,2013-11-29,2014-09-23,2015-09-17,2016-03-09,2016-03-11 all have official changed+periodic Y, but issuer original price open/close '--', so 6 REVIEW_NO_PRICED_TRADE_PERIODIC. Four older rows explicitly 030 minutes, March2016 rows have BLANK batch interval, not assumed 30 minutes. TPEx reported volume in THOUSANDS 0/1/1/0/1/0, not evidence of actual order fills and cannot be equated exactly to tiny share volume in FinMind raw.

Expected 18 source evidence gates: 6 REVIEW_UNKNOWN_STATUS; 3 REVIEW_PERIODIC; 2 REVIEW_NO_PRICE_UNKNOWN; 1 DENY_STOPPED; 6 REVIEW_NO_PRICE_PERIODIC. Zero source cases establish actually executable NORMAL opening fill. Original 2,232 16-code source volume events/controls untouched; the 16 historical EXIT codes remain a strongly nonrandom sample, not full-market all ordinary TWSE+TPEx.

## Reproducibility and boundaries

Exactly four isolated new paths: this frozen methodology, reusable pure Python state machine plus original 18-source replay, pure synthetic no-network regression tests, and a standalone workflow. Workflow job1 runs all research offline tests, downloads only four pinned prior private GitHub artifacts, checks hash and rebuilds original source 6149 and 8053 day/quote classification into a derived 18-row CSV, manifest and quality gate STOP_REVIEW_REQUIRED. Job2 uses GitHub Actions needs dependency to immediately follow job1 success in a separate runner, restoring the just-produced artifact and re-downloading all four SHA-pinned original archived sources, independently reconstructing output and validating exact bytes. No recursive triggers, new cron/automations or price APIs.

Source handling must remain PRIVATE NONCOMMERCIAL. No new FinMind, TPEx website or other market HTTP (only private GitHub source archive restore). Do NOT edit official scanner pattern_scanner_stage1_integrated.py, workflow stock_scanner_integrated.yml, LINE, Kronos, secrets, brokerage, original watcher/report schedules, original 16-code signals/control pairs, historical rights or returns.

Still unverified: actual complete historic 2006–2025 TWSE/TPEx individual issuer ordinary-share/venue/day roster including delisted, official stock/day no-execution and calendar, precise original legal company identities and share/cash corporate-action effective/crediting dates, original status publication timestamps, real price limit/auction queues/prepaid funds/settlement and after-cost portfolio OOS profits. This module is evidence-first scaffolding, NOT a live trading strategy.
