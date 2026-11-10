# Official market QA sources — TWSE first, TPEx for OTC

This isolated workflow performs **six bounded public API probes**, not a
full-market 20-year historical OHLCV backtest. It never accesses trading
accounts, FinMind paid APIs, LINE, Kronos, or Google Drive OAuth secrets.
TWSE and TPEx have separate stock universes; TWSE-only data cannot support
claims about all listed+OTC shares.

| Probe | Authority / endpoint | What it does **not** prove |
|---|---|---|
| TWSE halt notices | https://openapi.twse.com.tw/v1/exchangeReport/TWTAWU | Does not prove historical years of suspensions or long capital-reduction halts |
| TWSE holiday schedule | https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule | A publication-year holiday list is not the full instrument-specific trading calendar |
| TWSE ex-dividend notices | https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL | Announced events are not necessarily complete historic effective-date adjustments |
| TWSE latest daily trading prices | https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL | Does not constitute 10–20 years of daily prices or delisted-member evidence |
| TPEx trading halt/resumption history | https://www.tpex.org.tw/openapi/v1/tpex_spendi_history | Historical depth and delisted coverage still must be checked |
| TPEx latest stock quotes | https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes | Latest OTC quotes are not historical stock membership or adjusted prices |

TWSE Swagger: https://openapi.twse.com.tw/
TPEx Swagger: https://www.tpex.org.tw/openapi/

The response schemas are checked conservatively; empty data are
\`empty_not_verified\`, **not** proof that a company never halted.
Raw public response bytes are hashed SHA256 with collection timestamps.
Coverage still has **six unverified gates**: historical universe, official
calendar, corporate actions, point-in-time evidence, data licensing/retention,
and independent-source verification. These must be validated by qualified
evidence before a real-market pattern or PnL backtest is unblocked.

## Network retry and rate-limit policy

- HTTPS only; fixed official host allowlist.
- A maximum of **5 attempts per endpoint** (initial + 4 retries).
- A 20-second HTTP timeout and maximum 12 MiB response size.
- Retry *only* network resets/timeouts and HTTP 408, 429, 500, 502, 503,
  504 and transient Cloudflare 520–524 (such as HTTP 522 origin timeout).
  Do not treat 525/526 TLS/certificate failures as transient. Do **not** blindly retry HTTP 400, 401, 403 or 404.
- Exponential delays 2, 4, 8, 16 seconds plus randomized 0–0.5 seconds,
  bounded at 30 seconds. Honor numeric Retry-After when longer,
  still capped at 30 seconds.
- Pause 1.5 seconds between dataset calls. No infinite retries or
  heavy concurrent scraping.
- After retries are exhausted, write a machine-readable unavailable/error
  report, archive partial data and **STOP_ERROR** rather than silently
  treating missing prices/events as zero or as no halts.
- If official requests all succeed but historical evidence remains
  unverified, **STOP_REVIEW_REQUIRED**. This is an intentional stop.

## Backup and broker fallback

Research artifacts remain in GitHub Actions for 14 days. This isolated
workflow does not automatically upload to Google Drive; use the independently
verified, opt-in Drive backup workflow only for approved snapshots.

**Fubon Neo API is not enabled as a silent fallback.** The broker's
historical/candles endpoint documents listed/OTC daily stock data back to
2010 and each request must cover **less than one year**. Whether it
supplies historical suspension announcements is **not established**.
It requires authenticated market-data access and access terms review.
Do not store brokerage passwords/certificates in public artifacts or
repository code, or infer that K-line gaps are official suspension records.

Fubon documentation:
https://www.fbs.com.tw/TradeAPI/docs/market-data/http-api/historical/candles/

If official access repeatedly fails even with retries, investigate Fubon
only for **validated overlapping OHLCV fields** after explicit approval of
credential management, quota, historical depth, and redistribution/retention
rights. No fallback request occurs automatically.

## Reproduction

Run locally or in the separate GitHub Actions workflow:

    python -m research_backtest.official_market_probe --out history-quality-output
    python -m research_backtest.official_market_gate

The second command returns exit 2 on data/integrity errors or exit 3 on
unverified external evidence, and leaves a summary file inside the output
folder. No real stock patterns, orders, or backtested PnL are produced.
