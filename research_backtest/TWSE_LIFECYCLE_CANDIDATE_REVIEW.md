# TWSE 11542 new-listing vs 11543 exit: historical code-lifecycle CANDIDATES

Sources are two separately licensed OGD v1 TWSE official resources already
stored in the private repo's GitHub Actions artifacts. This isolated workflow
downloads ONLY those previous artifacts from GitHub; it does not issue any
new TWSE/TPEx website requests and never touches restricted TPEx web API.

- TWSE recent listings dataset 11542 run #43151110317: 797 source codes,
  420 entries with a source-reported first listing/trading date from 2011 to
  2026, 377 date UNKNOWN. Exact original 80,284-byte SHA256 pinned.
- TWSE terminated listings dataset 11543 run #43011367739: 265
  retrospective terminated-listed code/date/name events. Exact original
  51,814-byte SHA256 pinned.

The one-to-one CODE overlap is NOT a proven issuer join. Same code can
represent different companies across time. Same or changed name does not
prove identity, and dates can be retrospective or represent changed venue
status. The independent gate preserves these distinct dispositions:

1. Code overlap but missing source listing date: **UNKNOWN** start.
2. Source listing date later than an earlier exit: probable code reuse,
   reissuance, relisting or definition mismatch requiring independent
   unique-issuer validation; NEVER merge into one invalid interval.
3. Source start not later than exit, exact name: candidate interval
   **only**. Neither first tradable day nor ordinary-stock status proven.
4. Name mismatch in either bucket: flag; company rename can also occur.
5. Literal source notes containing "櫃轉市": TPEx -> TWSE transfer
   *leads*, with the source-reported date retained if available.
   Missing note/date never makes a verified effective transfer date.

Two derived CSVs list overlap candidates and OTC-transfer-note leads,
plus a source-hash provenance manifest and independent quality result.
No trading, PIT, price OHLCV backfill, corporate actions, strategy PnL,
production scanner, LINE, Kronos or broker credentials. Confirmed
source replay yields STOP_REVIEW_REQUIRED exit3; corrupted source fails
closed with STOP_ERROR exit2.
