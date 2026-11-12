# Frozen diversified REAL historical price source pilot (not profit backtest)

Eight stock/date cohorts were chosen BEFORE requesting real new data, to
expand beyond the 3 original handpicked surviving large companies.

* 1101 cement, 1216 food, 2882 financial, 2454 semiconductor and 3454
  (which exited the TWSE only in 2026): 2017-01-01 through 2025-12-31,
  evaluate volume events from 2020-01-01.
* 4733: TWSE retrospective code-level termination on 2016-08-31;
  source range 2008-01-01 through 2016-08-30, evaluate 2011-01-01.
* 3080: TWSE retrospective code-level exit on 2013-02-01;
  source range 2007-01-01 through 2013-01-31, evaluate 2009-01-01.
* 2479: TWSE retrospective code-level exit on 2007-12-24;
  source range 2004-01-01 through 2007-12-23, evaluate 2006-01-01.

The original officially archived TWSE retrospective exit evidence came
from GitHub Action run 43011367739. It is CODE-level, not confirmed
historic legal issuer identity, ordinary common-share class, true last
tradable session, or uninterrupted first-listing interval. Some source
histories may be absent or too short to obtain 500 prior bars. That
means UNKNOWN source coverage, NOT that a stock was never listed.

FinMind Free API rights: https://finmind.github.io/Pricing/
This pilot is strictly PRIVATE, NONCOMMERCIAL source research. The Free
tier allows per-stock historic TaiwanStockPrice with bounded requests;
whole-market per-day bulk needs a higher subscription and is NOT used.
Eight per-symbol price requests, at most eight limited dividend QA
requests, zero tokens/secrets, no paid endpoint, no forbidden TPEx page
crawls, no access-bypass and no public raw-price redistribution. API
request status and schema failures are reported rather than bypassed.

The private output contains canonical parsed provider original JSON data
lists, normalized valid OHLCV, T-close red/2x prior volume event lists,
source SHA256, missing/invalid rows, and per-ticker coverage statuses.
The canonical JSON lists are NOT byte-identical original HTTP envelopes.
The independent gate reparses these raw data lists and regenerates all
normalized bars and events, verifying exact source and derived hashes.
Missing data is never converted to zero-volume, absence of a company,
or a false zero strategy return.

Limited dividend-result dates cannot adjust returns or establish all
capital actions, true board/halt sessions, price limit/fill eligibility,
legal company identity or historical TWSE/TPEx stock-day census. Source
coverage is not a complete 2006-2025 full-market backtest and this
workflow produces NO investable returns/PnL or strategy rankings.

An independently revalidated source intentionally returns
STOP_REVIEW_REQUIRED exit 3 with errors=[] and a red Action status;
corrupt or zero warm-up source returns STOP_ERROR exit 2.
All production scanner, LINE, Kronos, secrets and user-scheduled
hourly monitoring / two-hour reporting remain untouched.
