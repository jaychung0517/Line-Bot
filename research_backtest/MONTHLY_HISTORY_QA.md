# Phase 4 — official monthly OHLCV QA (small automatic gate)

The **independent** GitHub Actions workflow
\`.github/workflows/tw_volume_monthly_history.yml\` auto-starts on the merge
that changes its workflow or the two research modules. It also accepts
manual workflow dispatch, but it has **no cron and no massive download**.
It runs all research fixture tests, a bounded six-stock-month experiment,
an integrity gate, and always stores an Actions artifact for 14 days.

Research samples (not an unbiased universe):

- TWSE: 2330, Jan 2010 / Jan 2016 / Jan 2025.
- TPEx: 8069, Jan 2010; 6488, Jan 2016 / Jan 2025.

The TWSE public historical enquiry states the per-stock daily information
begins 2010-01-04:
https://accessibility.twse.com.tw/zh/trading/historical/stock-day.html

**Source APIs (not the latest-day OpenAPI snapshots):**

- TWSE \`https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY\`, with
  \`date=YYYYMM01&stockNo=2330&response=json\`.
- TPEx \`https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock\`, with
  \`code=6488&date=YYYY/MM/01&response=json\`.
- These official website interfaces and response shapes must still be
  verified with real GitHub Actions retrievals. The TWSE per-stock endpoint
  cannot alone supply 2006–2009 data.

**Data handling:**

- Original HTTPS JSON bytes retained, SHA256 and fetched-at timestamp
  recorded for each sample.
- Normalize 民國 and Western dates to ISO, and convert TWSE shares/TWD versus
  TPEx 1,000-share lots / NT$1,000 values to common shares/TWD units.
- Exclude malformed, no-trade, zero or missing prices from usable bar
  counts but **record invalid rows**; never fabricate zero-volume bars or
  treat missing periods as a suspension.
- Unadjusted prices; no claim that dividends, capital reductions, suspensions
  or split effects are corrected.
- Every successfully fetched raw month is written atomically and retained as
  a per-file checkpoint. A subsequent attempt **within the same persisted
  output directory** replays it instead of re-downloading. GitHub-hosted
  runners start with fresh filesystems; automatic across-run restoration is
  **not yet enabled**. Artifacts can support later explicit resumption after
  an integrity-checked restore; do not claim permanent checkpointing.
- Use only fixed examples; there is no dynamic universe enumeration or
  unrestricted ticker/date input.

**Network and safety:**

- Five requests at most per stock-month, HTTP timeout 20s, 8-MiB body limit,
  exponential 2/4/8/16s backoff with bounded jitter, numeric Retry-After
  respected, and 1.5s pause between sample requests.
- Retry only connection/reset/timeouts, 408/429/500/502/503/504,
  transient Cloudflare 520–524 (e.g., HTTP 522 origin timeout), and
  transient HTTP-200 non-JSON (e.g., HTML WAF page). Stop on 400/401/403/404
  after one attempt; stop and preserve partial data on exhausted attempts.
- The machine-checkable QA gate verifies source identity, month alignment,
  row counts, duplicate dates, CSV schema and SHA256 integrity.
- **STOP_ERROR** for data/source failures; **STOP_REVIEW_REQUIRED** if sample
  probes run but complete historical membership, company actions, official
  calendar, PIT availability, data licensing, cross-vendor comparison and
  whole-market year-by-year coverage remain unverified.
- The full-volume pattern-event and stock-return analyses are **not**
  released by this workflow. This is deliberate: a successful bounded
  download cannot validate an unbiased 10–20-year market study.

**Scale planning, not yet activated:** do not naively issue millions of
single-stock-per-month requests. Before a full market backfill, assess
TWSE/TPEx official **daily market-wide** historical tables and permitted
batch access, implement repeatable database snapshots and external verified
resume, and budget API rate-limits and documented source retention terms.
Use Fubon API only after separate evidence for accessible daily history,
allowed uses and secure credential setup; its candles are not official
halt-event records.

Production \`pattern_scanner_stage1_integrated.py\`, its
\`stock_scanner_integrated.yml\`, LINE and Kronos are untouched. This phase
does not read Google Drive OAuth secrets or post to LINE.
