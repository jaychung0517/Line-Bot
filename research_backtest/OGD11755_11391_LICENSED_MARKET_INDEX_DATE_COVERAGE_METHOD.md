# Government OGD datasets 11755 and 11391 — bounded historic index-day coverage experiment

Preregistered 2026-11-13 before acquiring the two actual official original resources. RESEARCH ONLY. The purpose is to see whether two distinct *specifically licensed* index-history files actually contain enough dated evidence to help build a TWSE/TPEx historical trading day audit. This is not the completed 2006–2025 calendar, ordinary-share PIT universe, or an investable volume-breakout strategy.

## Exact sources and scope

1. TWSE: the government open-data catalogue https://data.gov.tw/dataset/11755 names "發行量加權股價指數歷史資料", from the Securities and Futures Bureau/Taiwan Stock Exchange. Its **explicit linked CSV resource** is https://www.twse.com.tw/indicesReport/MI_5MINS_HIST?response=open_data. Government Open Data License version 1, with attribution https://data.gov.tw/license. Published 2017-05-23 and marked daily updates; this does NOT establish the oldest actual row.
2. TPEx: https://data.gov.tw/dataset/11391 names "櫃買指數歷史資料", from the Securities and Futures Bureau/Taipei Exchange. Its **explicit linked CSV resource** is https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?response=data. Government Open Data License version 1, attribution https://data.gov.tw/license. Published 2015-12-03, marked daily updates; this does NOT establish that years before 2015 or 2016 can be fetched from the current single linked resource. A prior web text retrieval of this exact TPEx URL returned HTTP403; source 403/429 must be respected as access DENIED and no workaround attempted.
3. The separately published government annual holiday calendar OGD11761 was previously independently validated from one source exact CSV; it contained 2027 annual notices on 2026-11-13, which is not historical 2006–2025 full daily session history. Do not repeatedly fetch that unrelated source or equate it with this study.

The index OGD source licenses are limited to exactly those two corresponding source resources. They do NOT automatically license TPEx historical stock quote/status scraping, TWSE year-selector files, FinMind Free raw prices, market microstructure or vendor data. FinMind Free past research provider data stays PRIVATE NONCOMMERCIAL.

## Frozen GET and quality gates

At most TWO HTTPS GETs total, exactly the two source URLs above, with official host/path strict and response <=2,000,000 bytes each, at most 22 seconds per request and modest 1.2 second pacing. HTTP403/429 stops all further requests immediately, without retry, rotating addresses, authentication or CAPTCHA bypass. Each original accessible source response remains PRIVATE and is preserved with source URL, fetched-at UTC timestamp, dataset license and publisher attribution, raw SHA256 and byte count. A source that is denied, missing, too large, HTML instead of data, non-UTF8 or unparseable is NOT VERIFIED, never treated as a market holiday or source of invented dates.

Validate only unambiguous named original date and index-close columns, ROC or Gregorian source dates, and positive finite index values, with no duplicate dates. Report exact observed row counts per actual year, first/last dated index observations, the number of years in 2006–2025 with at least one row, and separate source failures. Do not output original quotes in public commit. Even twenty years each with one index row is NOT a complete trading-calendar coverage certificate. Missing any date means UNKNOWN, not proof venue CLOSED, and index evidence from one venue cannot certify the other venue's status.

A real dated index observation is historic market-index evidence only, not evidence of an individual issuer's ordinary share legal identity or executable T+1 limit order fill; original publication time at historical signal T is unknown. The 16 retrospective code/2,232 frozen volume event T dates, controls and prior returns remain untouched and cannot be removed by retrospective data quality hints. Full 2006–2025 PIT ordinary-share universe, exchange CLOSED/OPEN daily completeness, issuer-level stop/periodic/zero quote, corporate action settlement, fees and OOS after-cost profitability remain NOT VERIFIED. Gate stays STOP_REVIEW_REQUIRED.

## Automated replay

New independent four-path research PR: this preregistration, Python original OGD source replayer, no-network synthetic tests, and standalone two-job GitHub Actions workflow. Job1 runs all prior research tests, does at most two *new original licensed* source GETs, and privately archives the original CSV/JSON bytes and limited coverage manifest. Job2 starts automatically on job1 success via GitHub needs dependency, restores original first-job artifact and independently reparses original bytes/SHA/dates/coverage with NO fresh market HTTP.

Derived evidence may be privately backed up in user's existing owner-only Google Drive research folder after validation and source-specific attribution. This is not an approval to bulk download historic years. If current sources are limited to recent rows or blocked, do NOT repeatedly call the same source; instead seek explicit older yearly licensed archives or official calendar access rights, including both venues.

Production isolation: no change to pattern_scanner_stage1_integrated.py, stock_scanner_integrated.yml, LINE, Kronos, brokers, secrets or existing hourly monitor and two-hour read-only report. No original stock signals, control events, transactions or live trading modified.

### Attribution

Financial Supervisory Commission Securities and Futures Bureau / Taiwan Stock Exchange — OGD data 11755, weighted index historical records, https://data.gov.tw/dataset/11755. Government Open Data License v1, https://data.gov.tw/license.

Financial Supervisory Commission Securities and Futures Bureau / Taipei Exchange — OGD data 11391, TPEx index historical records, https://data.gov.tw/dataset/11391. Government Open Data License v1, https://data.gov.tw/license.
