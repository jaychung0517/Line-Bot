# Eight-stock real volume spikes vs matched nonspike red-K controls

This adds a *retrospective exploratory* same-stock/year/price-pattern
reference group for the eight newly archived 2006–2025 historical
issuer-CODE source windows, before drawing even preliminary claims
about the red volume signal. This is not a full-market, randomized
causal, or executable Taiwan stock strategy backtest.

Original data rights and provenance: PRIVATE NONCOMMERCIAL FinMind Free
per-security source archive [Action #43172586047](https://github.com/jaychung0517/Line-Bot/actions/runs/43172586047).
Only eight preselected codes: 1101,1216,2882,2454,3454,4733,3080,2479.
We independently replay original source SHA256s, source QA, 15,136 valid
OHLCV and all 875 red T-close 2x-volume events, and independently
regenerate all seven T-1-only price-pattern flags. ZERO new provider
HTTP, no raw price data in this new output, no commercial use or
licensed whole-market premium API access. Some codes match OFFICIAL
retrospective terminated TWSE records, but historical issuer-day legal
identity, common equity, actual first/last tradable sessions and
continuous listing are NOT verified.

## Explicit matched-reference procedure (chosen after looking at pilot)

For each of 8 groups (ALL_EVENTS, seven possibly overlapping T-1
price-pattern flags), retain all 875 original group-eligible signal
observations. Events that fail the prior raw 252/forward 10 source QA
are labelled SOURCE_QUALITY_EXCLUDED, not interpreted as poor returns.
Events that pass initial QA but fail limited forward T+10 dividend-date
or endpoint QA are labelled FORWARD_ACTION_OR_CENSOR, never used in
tradeable T eligibility. For strict-QA events, choose one control
day that meets ALL:
1. SAME ticker and SAME Gregorian calendar year, and the SAME T-1
   price-pattern flag for a named-pattern group;
2. red T K but does NOT double prior V1/V5/V60 volume, with at
   least 500 prior valid historic observations;
3. >10 observed stock-bars from ANY confirmed T-close volume spike
   (not merely source-quality-valid signals);
4. within 63 observed stock-bars of that historical volume day, with
   complete +10 observed-bars and same strict original-price/limited
   dividend-date ex-post source QA;
5. nearest observed date wins, earlier date on tie, one control use
   per named group. Controls MAY be selected from after the signal:
   this is a RETROSPECTIVE control, not an ex-ante trading strategy.

Any legitimate T red candle with hidden 2x volume is rejected as a
control. Actual provider calendar may skip trading suspensions;
official market session registry and corporate actions/rights/tick
limits are NOT independently verified. Match window and filter
thresholds were chosen after inspecting first three-stock results,
so this is NOT an untouched sample-out-of-sample validation. Matching
same ticker/year/pattern does not match market direction, volatility,
stock-specific news or time-varying spreads.

Each group reports original/initial QA/strict QA/paired/unmatched
denominators, per-ticker and per-era coverage, and UNFILLED raw
T+1 observed-open to T+1/3/5/10 observed-close differences in
percentage points for signal versus historical matched nonspike
control. This is NOT average alpha, strategy PnL or statistically
established volume causality. Use repeated issuer-year cells and
clustered events cautiously; patterns overlap, provider dividends
are incomplete, prices are unadjusted and hypothetical return
observations may be heavily correlated. Particularly 2479's
original zero-price data remain blocked rather than imputing zero.

If the source-valid replay succeeds, the independent quality gate
intentionally exits code 3 STOP_REVIEW_REQUIRED with errors=[];
GitHub may show a red workflow, but source-derived statistics are
reproducible. True source mismatch -> STOP_ERROR exit2. NEVER
promote the production scanner, live trading, LINE, Kronos,
credentials or existing hourly/two-hour automations.
