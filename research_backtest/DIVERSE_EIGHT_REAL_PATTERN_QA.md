# Eight real historical stocks: original raw OHLCV QA and seven T-1 patterns

This research-only replay is based EXCLUSIVELY on the already archived
PRIVATE NONCOMMERCIAL eight-stock FinMind Free provider source from
GitHub Actions run 43172586047 (original ZIP SHA256
24881c6e8d5576787ed309a6196ce9527fdbfe50a764e96222ba95f1b3667a8a).
The independent original-source gate reparses original canonical provider
JSON data lists, validates each file's pinned SHA256, and regenerates all
15,136 normalized valid bars and 875 T-close red/2x prior-volume events.
There are 8 frozen issuer-code/date cohorts including historical TWSE
terminal-listing code leads 2479, 3080, 4733 and 3454's 2026 exit.
These are retrospective code-level leads, NOT verified legal identity,
common-stock class, actual last tradable session or PIT security membership.

## Ex-post source quality diagnostics, NOT a real-time entry signal
For each event find its original provider-row index (BEFORE original zero
price/invalid OHLCV rows were omitted). Fail initial conservatively
predeclared QA if ANY invalid provider price appears in the prior 252
original SOURCE records INCLUDING event, or next 10 original SOURCE
records, OR T has a provider limited dividend-date `near_action` flag.
Provider invalid records can include source zero-OHLC/trading halt/
malformed price bars. Do not conflate absence with no historic listing.
This source rule was explored after seeing initial poor-quality prices,
and is NOT preregistered prospective strategy selection.

A stricter, independent OUTCOME-quality tag also requires valid
T+10 OBSERVED BARS and absence of a listed provider dividend date
between T and T+10. Looking forward is allowed **only to determine
research outcome quality after the event**, NEVER as a signal feature
known before entering. Provider dividends are incomplete for all
corporate actions, capital reductions, splits, suspension, dividends
as total returns or legal final trading eligibility: `strict` does NOT
mean backtest-certified or tradeable. Unadjusted stock return should
not be treated as investor total return.

For ALL 875 originally confirmed events, retain individual source
date, code, cohort, source raw QA flag, two separate dividend-action
risk flags, horizon right-censor, ORIGINAL seven T-1-only price-pattern
labels and T+1 open to T+1/3/5/10 close hypothetical UNFILLED
unadjusted gross percent changes. Never use event T prices/volume or
T+future to compute the T-1 pattern labels. Publish denominators at
three levels: original all events; initial source QA pass; strict
forward/limited action QA pass. For patterns and eras (historic
2006–2016 ex-post terminated leads vs modern 2020–2025) report
counts, right-censor and descriptive mean/median/positive fraction,
with a separate 0.38% transaction-fee SENSITIVITY that is NOT actual
execution or net PnL. Both eras have very different preselected
company sets; NEVER compare pooled means as causal regime effects.

This is still eight nonrandom ticker-code histories. 2479's 2006–2007
raw OHLCV source invalid episodes can contaminate all its earlier
252-row pattern lookbacks. Retain ALL invalid/unknown and censored
signals in output and never silently convert them to failure trades.
No market/sector matched controls, out-of-sample independence, official
session calendar, full 2006–2025 market census, ordinary shares PIT,
adjusted corporate actions or executable after-close next open
simulation are yet validated.

ZERO new FinMind API HTTP, no redistributing provider raw prices in
this artifact, no scraping restricted TPEx pages, no paid/commercial
FinMind use (Free source only permits private noncommercial research),
no production scanner, LINE, Kronos, broker orders, secrets, or change
to hourly/two-hour user automations. Source-valid independent replay
intentionally STOP_REVIEW_REQUIRED exit3/errors=[]; real mismatch
STOP_ERROR exit2. The GitHub Action may therefore be red on VALID data.
