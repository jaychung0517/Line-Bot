# TWSE historical delisting evidence — survival-bias audit (Phase 6)

The official Taiwan Stock Exchange lists terminated listings with a reported
**delisting date, company name and code**. The research-only job accesses the
fixed official HTML endpoint:

https://www.twse.com.tw/company/suspendListingCsvAndHtml?lang=zh&startYear=&type=html

Only one official source is queried, with up to 5 attempts on transient
network errors and HTTP 408/429/5xx including 520–524 origin errors;
HTTP 400/401/403/404, unsafe redirects and invalid schemas cause
`STOP_ERROR`. Timeouts are 20 seconds, response body capped at 6 MiB.
Raw bytes, collection date, SHA256, CSV normalized rows, yearly
counts and integrity audit are stored in GitHub Actions for 14 days.
No vendor login, paid data, broker authorization or secrets.

**Historical interpretations and limitations:**

- Delisted names/codes are **retrospective survivorship-bias evidence**, not
  proof of point-in-time information on any earlier signal date.
- This endpoint's row may contain non-ordinary securities and code/name
  changes. Neither company type nor reuse history is established by four
  digits alone. The schema marks `security_type_verified=false`.
- No exact trading cessation mechanism is inferred from the date. Delisting
  does **not** imply a prior halt, nor does reusing a code imply continuous
  identity. Exchange transfers, mergers, listing intervals and true
  ordinary-share classification remain separate evidence.
- This only covers **TWSE**. TPEx terminates OTC listings separately:
  https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html
  The OTC page is a research lead, not yet an integrated verified API.
- Official 2010–2026 daily market-wide price snapshots were previously
  sampled. We still require unadjusted historical OHLCV backfill,
  event-time corporate actions, listing-start and delisting intervals,
  PIT data release timestamps, independent validation, and use terms before
  actual market-wide performance comparisons.
- The research job exits `STOP_REVIEW_REQUIRED` after a valid official
  delisting source because the **full historical universe is not verified**.
  This is a research-quality stop, not a failed download.
- No buy/sell decisions, LINE alerts, production scanner, Kronos edits,
  or unsupervised all-market backfill occur in this phase.

**Replication:** `python -m research_backtest.twse_delisted_probe
--out twse-delisting-output`, then `python -m
research_backtest.twse_delisted_gate` from the repository root.
