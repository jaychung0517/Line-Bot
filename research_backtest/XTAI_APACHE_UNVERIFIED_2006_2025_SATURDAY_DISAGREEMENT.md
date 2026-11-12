# 2026-11-13 — 2006–2025 Apache-2.0 XTAI provisional calendar vs frozen 16-code real source date conflicts

PRE-REGISTERED source-only quality verification, not an official full-market calendar or executable backtest. This second stage follows merged government index source PR #90: the source-specific licensed OGD 11755 TWSE and OGD 11391 TPEx original *current* index responses both provide exactly NINE November 2026 dates (Nov02–Nov12), ZERO of any 2006–2025 dates. This prevents us from deriving a complete 20-year official calendar from the two OGD links. NEVER re-fetch the same two sources to pretend it solves the old session calendar.

## Alternative PROVISIONAL reference (software license, not exchange tape)

The open-source Python package exchange_calendars, pinned exactly version 4.13.1, includes XTAIExchangeCalendar for the Taiwan Stock Exchange; license **Apache License 2.0**, available at https://github.com/gerrymanoim/exchange_calendars/blob/master/LICENSE. Source is https://github.com/gerrymanoim/exchange_calendars/blob/master/exchange_calendars/exchange_calendar_xtai.py . This is community-maintained calendar rule code, not an official exchange day/session dataset. Its license covers source code reuse with attribution/conditions; it does NOT automatically license underlying TWSE/TPEx historical exchange data or prove accuracy. It contains holiday-date and typhoon exceptions, but no claim that all historical makeup Saturday sessions are represented, nor that TPEx historically shared the exact same dates.

Pinned package 4.13.1 XTAI generated **4,900 candidate OPEN dates** between 2006-01-01 and 2025-12-31. Neither candidate OPEN nor candidate CLOSED may be promoted to the existing strict evidence-gated session engine as INDEPENDENTLY VERIFIED official OPEN/CLOSED without genuine source-day corroboration.

## Exact immutable original sources

- Original PRIVATE FinMind Free NONCOMMERCIAL 16-code historical provider source (previous GitHub Artifact #13937221202, ZIP SHA256 5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952). All 16 source provider member SHA/length/count verified and 26,580 original raw provider stock/date records, 26,363 normalized valid priced-K and 2,232 frozen red+2x volume signals preserved. Only original RAW dated stock/day evidence from within 2006–2025 is compared; no OHLC, provider volume, dividend, return, original matching controls or original signals are altered or redistributed.
- Original TWO newly licensed OGD current index responses (merged PR #90, private Artifact #13992627430, ZIP SHA256 e58e633edba44d6c38bebe35eb38660617f7d374dfd4622fc41fbb8b3a649c92). Verify both exact original response bytes and dataset 11755 / 11391 source-specific OGD license attribution, parse nine TWSE and nine TPEx 2026 Nov02–Nov12 index dates and compare with XTAI for a SMALL RECENT agreement check only. Current index dates are not old market dates and not issuer fills.

## Why this extra source-quality test matters

Independent retrospective original private stock provider data shows **140 stock/day records** among 16 historical code episodes on **23 distinct Saturdays** in 2006–2018 that the pinned XTAI reference calendar labels CLOSED. Historical original per-stock quoted trading on a Saturday suggests a potentially missing makeup trading session; it is NOT by itself proof that the stock legally traded as ordinary shares or that the other venue was open. Some private source records might reflect data mistakes or security history; they remain SOURCE MISMATCHES pending actual official primary day proof.

One contemporary regulatory action reproduced at https://www.lawtw.com/archives/351124 explicitly describes 2006-10-09 TWSE/TPEx/futures holiday and **2006-10-14 Saturday make-up trading session**, and official TWSE investor education https://investoredu.twse.com.tw/pages/TWSE_InvestmentQA.aspx?ID=14 says scheduled weekdays PLUS officially announced additional trading days. However the contemporaneous document is a THIRD-PARTY REPRODUCTION rather than independently authenticated original signed regulator bulletin. Do not assert ALL other 22 Saturday source dates are officially confirmed open without their dated contemporaneous public notices. XTAI date list is a provisional reference that can be used to identify disagreement, NOT a certified substitute for independent 2006–2025 TWSE + TPEx venue calendar.

Exact conditions to be reproduced from frozen evidence: 16 original issuer code episodes, 2,232 unchanged original red+2x historical source signals; 4,900 XTAI candidate dates 2006–25; 23 unique source-observed dates not in XTAI, all Saturdays; 140 original stock/day records across them. In the Nov 2026 small source subset, nine original TWSE and nine original TPEx current index days all coincide with XTAI's candidate dates. That 9-of-9 current agreement does not validate the old 20-year history or all unlisted dates.

Emit only private derived annual/year counts, source-observed Saturday date/code counts, SHA references and FAIL-CLOSED quality gate STOP_REVIEW_REQUIRED. No original raw provider price or execution result emitted, and NO NEW market website/FinMind/TPEx HTTP from either workflow job. The code dependency may be installed from PyPI at pinned version, but it is software, not a historical market-data feed.

## Automated dependent replay and conditions

Four standalone research-only files: this method, pure source SHA and candidate calendar audit Python, synthetic no-network tests (minimal runner doesn't require dependency import), and an isolated GitHub workflow that installs exactly exchange_calendars==4.13.1 for first job, restores TWO existing private original ZIPs, recomputes candidate session conflicts, saves private derived summary. Independent second GitHub job immediately follows via needs, installs same pinned software package and re-downloads exactly same pinned private GitHub Artifacts, regenerates derived CSV/manifest/gate BYTE-EXACT. Do NOT claim 20-year official market sessions, as-of-T data availability, corporate actions, limit-order prices/fills or after-cost OOS returns.

Formal scanner pattern_scanner_stage1_integrated.py and workflow stock_scanner_integrated.yml, LINE, Kronos, accounts/secrets, trading, hourly autonomous monitor and two-hour read-only report unchanged. Source provider usage remains PRIVATE NONCOMMERCIAL. No old 2,232 research source event pattern selection, control or result changed.

### Attributions

Calendar rule source (community software): exchange_calendars, XTAI, Apache License 2.0, source https://github.com/gerrymanoim/exchange_calendars ; license https://github.com/gerrymanoim/exchange_calendars/blob/master/LICENSE.

Historic private provider sources belong to their respective providers and are subject to FinMind Free NONCOMMERCIAL private limitations; not redistributed.

Government dated recent public index references: 金融監督管理委員會證券期貨局／臺灣證券交易所，OGD11755 https://data.gov.tw/dataset/11755 ; 金融監督管理委員會證券期貨局／證券櫃檯買賣中心，OGD11391 https://data.gov.tw/dataset/11391 ; 兩者依政府資料開放授權條款－第1版 https://data.gov.tw/license 釋出。
