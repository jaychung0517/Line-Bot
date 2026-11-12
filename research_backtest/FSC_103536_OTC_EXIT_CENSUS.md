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

## Actual 2026-11-12 official response: only TWO months, one blank count

[PR #40](https://github.com/jaychung0517/Line-Bot/pull/40)
passed **362 offline tests** and merged; the one-request licensed
[GitHub run #43137412224](https://github.com/jaychung0517/Line-Bot/actions/runs/43137412224)
successfully downloaded the source CSV on its **first HTTP attempt**.
[Raw/QA artifact #13907673216](https://github.com/jaychung0517/Line-Bot/actions/runs/43137412224/artifacts/13907673216)
contains 576 unmodified source bytes and SHA256
`bdbfbfb06d15971ce3f42513fa877b889380afca439879fec719f3cb096f3a48`.
The initial parser correctly STOP_ERROR'ed rather than guessing unknown
count formats.

Direct inspection of **that archived original source** found only:

| Source year/month | Initial OTC listings | Terminated OTC listings | Publication field |
| --- | ---: | ---: | --- |
| 202604 | 3 | **blank / unknown, NOT 0** | 20260617 |
| 202605 | 5 | 1.0 (integer-valued 1) | 20260617 |

The source **does not deliver a long 2006–2026 historical monthly
series**. Months before 2026-04 are entirely absent from the single
official CSV; the missing termination count in 2026-04 is **unknown**.
The document title and government license cannot justify inventing
missing history or concluding that no historical issuer delistings
occurred. `1.0` is an integer-valued numeric representation, unlike a
fractional occurrence which must be rejected.

[Corrective parser] now distinguishes missing-vs-zero count values,
accepts integer-valued decimals only, records count-field missingness
*separately* from missing month rows and returns a conservative
`STOP_REVIEW_REQUIRED` once raw and normalized SHA256 are reproducible.
Only observed **nonblank** monthly values contribute to totals, which
must **not** be labelled a complete history or a denominator for the
reported 583 retrospective individual delisting records. A raw
`公告日期` is not an independently verified historic as-of release time.

**Research implication:** Do NOT re-download/re-probe this same
two-month CSV to try to manufacture 20 years of history; seek a
different specifically licensed historical archive or authoritative
dated issuer-level source. Continue work on market-day OHLCV coverage
and event-PIT gates separately.
