# New source unlock: 2001+ exits, action references, market benchmarks

This phase prioritizes larger historic security data beyond the
nonrandom 8-stock pattern pilot. It tests 13 fixed FinMind Free
PRIVATE NONCOMMERCIAL queries, not a public data mirror.

Official provider reference:
https://finmind.github.io/Pricing/
https://finmind.github.io/tutor/TaiwanMarket/Fundamental/
https://finmind.github.io/tutor/TaiwanMarket/Technical/

## Locked request plan

* One global TaiwanStockDelisting table (documented from 2001-01-01,
  published example with no data_id). Count 2006–2025 retrospective
  terminated code/date leads and compare TWSE historical code leads
  3454, 4733, 3080 and 2479. Delisting is NOT a complete listing
  episode, legal issuer identity, PIT security membership or market
  company-day census.
* Two TaiwanStockTotalReturnIndex benchmark histories data_id TAIEX
  and TPEx, requested 2003-01-01 through 2025-12-31. Benchmark
  time series are NOT stock total returns.
* Eight per-code TaiwanStockCapitalReductionReferencePrice requests,
  1101,1216,2882,2454,3454,4733,3080,2479, only documented
  from 2011-01-01 onward. Missing pre-2011 events must remain unknown.
* One documented global TaiwanStockSplitPrice request and one global
  TaiwanStockParValueChange request bounded 2020-2025.

These 13 calls were fixed before seeing any of their source results.
The Free plan has noncommercial-only rights; paid Backer+ all-stock
price-by-date, adjusted TaiwanStockPriceAdj, commercial products
and raw data redistribution are not authorized. Do not use token,
paid endpoint, forbidden TPEx delist scraping, secrets, or bypass 400
or 402 restrictions. Sequential bounded one-second intervals only.
Private source evidence saved under private GitHub Actions artifacts,
canonical provider data JSON lists with SHA256; these are NOT
byte-identical raw HTTP envelopes.

The independent quality gate rereads every stored original source,
validates SHA256, exact source request parameters, original dates,
source row counts, historical exit code counts, and available index
observations. Unavailable source is UNKNOWN, never a fabricated
zero-count market population. Missing Free permissions must be
reported explicitly rather than bypassed.

Available data are merely historical exit and corporate-action
leads and index benchmark candidates; not a complete 2006-2025
TWSE+TPEx ordinary stock historical issuer-day census, legal
company ID, adjustment factor, stock total return, correct
trading session or validated T+1 fills. Provider company names
may be retrospective and look-ahead unsafe. Trading and
causal conclusions remain unverified. All market-wide and
commercial permission gates remain FALSE.

Source-valid restricted evidence returns STOP_REVIEW_REQUIRED
exit3/errors=[] intentionally red GitHub. Zero usable data
or tampered evidence STOP_ERROR exit2. This research-only work
must not alter production scanner, LINE, Kronos, brokerage,
secrets or the hourly/two-hour user automation schedules.
