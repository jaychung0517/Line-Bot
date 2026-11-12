# FSC OGD #103536 — historical monthly OTC listings and exits (aggregate-only)

**Source**: Government open-data portal dataset
[上櫃公司資本變動統計表_NEW #103536](https://data.gov.tw/dataset/103536),
published by the Financial Supervisory Commission Securities and Futures
Bureau. The portal explicitly labels **政府資料開放授權條款－第1版**,
and links the exact single-resource CSV:

`https://stat.fsc.gov.tw/api/v1/public/datasets/103536/export`

This is a **separate publicly licensed** source and is not the TPEx
website's restricted terminated-listing page `company/deListed`.

## What it can answer

The portal declares fields including `年月`, `初次上櫃家次`,
`終止上櫃家次`, and `公告日期`. A successful official CSV
retrieval will permit a **retrospective series** of observed initial
listings and terminations *by month*. The code independently parses ROC
and Gregorian month formats, audits duplicate months, sums only
observed-month counts and measures missing months between first/last
observed months. A zero reported termination count is an actual
observed zero; an entirely missing month is **NOT zero**.

This can serve as an **aggregate quality and anti-survivorship check**:
if a future licensed company-level terminated-listing inventory or
listing-interval database counts fewer exits than this OGD source for
the same verified market, month, and definition, the mismatch must
be investigated before any backtest. The sum of aggregate counts is
not necessarily the number of distinct issuers (corporate transfers,
relistings, backdated revisions and classification require resolution).

## Scope and acceptance

- Fixed official HTTPS one-resource GET, 20s timeout, maximum 8 MiB,
  up to five temporary network/HTTP 408/429/5xx/522 retries. No
  automatic years/pages, no restricted TPEx website queries or secrets.
- Preserve raw official CSV bytes, retrieved-at timestamp and SHA256.
  Convert only month, initial-listing count and terminated-listing
  count into a minimal CSV, independently hash and replay from raw.
- Record first/last source month, months observed, gaps within the
  observed span, annual coverage and aggregate observed listing/exit
  totals. Missing or changed columns, duplicate months, fractional/
  missing counts, redirects and unexpected data formats are errors,
  not zeros. No assumption on publication-day/PIT knowledge.
- Separate research-only GitHub workflow
  `.github/workflows/tw_volume_fsc_monthly_exits.yml` auto-runs
  **once upon its code merge to main**. The source Artifact is saved
  for **14 days**, not verified independently restorable permanent
  storage.
- Even after legitimate retrieval the gate intentionally stops
  `STOP_REVIEW_REQUIRED`, requiring separately verified security
  identifiers, month definitions, market-trading calendar, daily
  OHLCV coverage, corporate actions, point-in-time conditions and
  licensed historical price history before whole-market returns.
- A current government dataset labelled historical may cover fewer
  years than requested. **Actual first/last month and missingness
  must be measured live**, not inferred from its title or listing date.

**Next decision**: If the source reaches at least 2006–2026 with
complete observed months, use it as an *independent aggregate
denominator* for a separately licensed company-level inventory. If
not, document the coverage gap and seek an official historical source
without fabricating missing periods. Do not equate the TPEx website's
retrospective `totalCount=583` with these monthly aggregate counts.

This research stage does not modify production scanner, LINE, Kronos,
trading execution, brokerage credentials or any other workflow.
