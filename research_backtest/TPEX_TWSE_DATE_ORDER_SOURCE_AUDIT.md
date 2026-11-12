# Historical TPEx application vs TWSE 櫃轉市 transfer-source date-order candidates

Reuses TWO already preserved OGD-1.0 research artifacts ONLY, without
new stock market network calls:
- TPEx government open data #11394 from run 43155784184 (825 application
  events and 775 distinct code strings, 689 rows with source trade dates).
- TWSE government #11542/#11543 earlier source-provenance audit
  run 43151992363 (241 unique latest-name/櫃轉市 source-note candidates).

Explicit original raw SHA256 pinning, two prior source QA checks,
independent reparse and derived canonical CSV replay. The output is 241
source-code/date-order rows with TPEx application event counts and observed
trading dates. Missing application is UNKNOWN, not a never-listed company.
Matching codes or dates ordered correctly are NOT established transfer days,
same business registration ID, common-share security type or fill eligibility.
Historic issuer-day PIT, TPEx termination, source-name timestamps, daily
OHLCV, sessions and adjusted corporate actions remain unverified. Safe
source replay intentionally STOP_REVIEW_REQUIRED exit3; bad source STOP_ERROR
exit2; both block running a real market-wide PnL backtest.

This is an independently measurable numerator on application/event
SOURCE coverage, NOT a verified 2006–2025 ordinary-stock universe.
No production scanner, LINE, Kronos, account secrets or brokerage changes.
