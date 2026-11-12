# Historic TWSE + FinMind terminated stock-code source crosswalk

Research aim: build a historical **EXIT-CANDIDATE** audit from two
independently acquired private/source-validated archives, not merely
retune the eight selected stock prices.

Original sources (both pinned by immutable internal SHA256):
- Provider FinMind Free NONCOMMERCIAL private retrospective
  TaiwanStockDelisting response, 2001-present; original source
  GitHub Action 43184879171, artifact 13928261554.
- Official TWSE ONLY retrospective terminated-listing archive
  source run 43011367739, artifact 13849639713, 265 source rows
  2001-2026. Official TWSE list DOES NOT cover TPEx.
These sources may have retrospective company name changes
(e.g. 8497); NEVER join or compare stock_name as PIT identity.

Filter ONLY exit dates 2006-01-01..2025-12-31. Exclude 00 and 91
prefix, non-four-digit and alpha-coded fund/DR candidate codes
to match the original user's stated screening universe. **This
is a code-format heuristic, NOT proof a ticker was ordinary
common stock, continuously listed, or accessible to retail.**
Keep excluded rows in source archives and their excluded counts.
A stock whose exit date is in 2026 (e.g. 3454) must NOT be excluded
from the 2025 historical universe.

Classify each union code into exactly one group:
1. BOTH_DATE_AGREE: same ID and exact ex-post exit date. Supports
   a source crosscheck but NOT corporate identity/listing PIT.
2. BOTH_DATE_CONFLICT_REVIEW: both sources same code but different
   dates. Must hold for human adjudication.
3. FINMIND_ONLY_VENUE_UNVERIFIED: NEVER assume it means TPEx.
   Could reflect OTC, coverage gaps, episode changes, or a
   nonmatching source definition.
4. OFFICIAL_TWSE_ONLY_CODE_REVIEW: official retrospective exit
   but absent from this private FinMind candidate source. The
   2432 exit/listing/name-change history is a known lead.

Emit a 2006–2025 exact candidate code/date union CSV with explicit
historic legal company identity false, ordinary-share type false,
listing-episode start false, and venue flag only where official
TWSE ex-post confirms a venue at the exit date. No event-day
eligibility, actual trade return, company names or FinMind original
raw data in the derived CSV. Publish source coverage and
source-date disagreement counts by original year.

Revalidate both original artifact source manifests/quality gates,
all six internal SHA256 hashes, complete CSV reconstruction
and counts. Source-valid => STOP_REVIEW_REQUIRED exit3 and
errors=[] intentionally red. Corruption or promoted unsupported
historical issuer/ordinary share market-wide claim => STOP_ERROR.
Do not infer that FinMind-only names are OTC, that the union
covers all TWSE/TPEx historical ordinary securities, or that
even exact source exit dates establish beginning listing dates.
The next step should inspect true TPEx retroactive exits and
per-symbol licensed historic daily price/market calendar before
adding any more strategy samples. No production scanner,
LINE, Kronos, brokerage, secrets or hourly/two-hour user
automations changed.
