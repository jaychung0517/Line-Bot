# Real 8-stock/875-event matched-control cluster dependence and price continuity

This is an OFFLINE, internal/noncommercial diagnostic, NOT a licensed
commercial 2006–2025 TWSE/TPEx all-stock backtest, ordinary common-share
issuer-day PIT census, historical corporate-action adjustment, causal
volume impact or actual investable strategy PnL.

## Exact archived and independently replayed inputs
- PRIVATE original FinMind Free NONCOMMERCIAL eight preselected stock-code
  price/provider-source [run 43172586047](https://github.com/jaychung0517/Line-Bot/actions/runs/43172586047),
  15,136 valid unadjusted OHLCV, 875 T-close confirmed red and volume
  >=2× any V1/V5/V60. Four stocks have retrospective TWSE-exit code
  date leads, not certified same historic legal issuer/security. Source
  manifest SHA256 pinned, quality gate pinned; independent original
  8-stock source reparse and original event reproduction executed.
- PRIVATE 8-group T-1 pattern/retrospective red NON-spike matched control
  [run 43175905873](https://github.com/jaychung0517/Line-Bot/actions/runs/43175905873),
  1,424 group-event rows (875 all events, groups overlap), 783 strict
  outcome-QA events with 329 matched nonspike controls. Matched source
  CSV/manifest/quality gate all have exact pinned SHA256, and every row
  is independently reproduced from the earlier price sources.
- The original price source may have malformed or zero OHLCV observations;
  those are handled by the existing conservative QA. Provider dividend
  dates are NOT an exhaustive ledger of rights, splits, capital
  reductions or suspended sessions. FinMind Free use NONCOMMERCIAL
  only, no new market HTTP, no raw licensed price CSV republished here.

## Fixed exploratory robustness audit (NOT performance optimization)
1. For each ticker, sort ALL 875 original spike dates (including
   source-QA-failed/unmatched), keep earliest, then only keep another if
   its originally observed stock-bar index is MORE THAN 5, 10 or 20
   from previous KEPT signal. 0 = complete original baseline. Inclusion
   depends exclusively on ticker and event T date, NOT pattern,
   matching outcome, realized return or next trading prices.
   Apply same inclusion set to all seven T-1 overlapping pattern groups.
   Do NOT rematch existing controls (which may be future-dated).
2. Preserve original, kept and excluded source-event counts; quality
   excluded/forward missing/unmatched/matched/observation censored
   counts. For each group and each T+1/T+3/T+5/T+10 observed-ticker
   horizon, report number of historical pairs and mean/median,
   positive fraction, leave-one-TICKER and leave-one-TICKER-YEAR
   sensitivity range. These are influence diagnostics, NOT robust
   confidence intervals, statistical significance or independence.
3. Independently examine T+1 through T+3 *unadjusted* stock-bar price
   paths for both event and matched control; record maximum of
   absolute overnight (today open / previous close) and close/close
   daily gap. Flag maximum >=8% and >=10% separately. An exceptional
   move may be genuine price-limit trading, market news or source
   corporate action. NO threshold is automatically considered an
   error, a split, a proof of total return, or a reason to silently
   remove a favorable/unfavorable trade. Even ZERO threshold flags
   does NOT establish action-clean or historically tradable data.

Source windows/eras deliberately differ and the original 8 ticker
codes are nonrandom; 2479 had source contamination, and most
individual patterns lack enough matched nonspike controls. This audit
tests stability of the already selected non-volume controls and cannot
identify causal uplift or improve a deployable strategy. Thresholds
were chosen after seeing pilot results and are not an untouched
forward-out-of-sample confirmation. Next genuine work: independent
historical issuer ID/ordinary-equity/security session, FULL corporate
action event ledger/adjustment and legally licensed broad stock pool,
predeclared OOS and benchmark-matched portfolio/fills.

This research-only Action deliberately exits STOP_REVIEW_REQUIRED,
code 3, errors=[] for verified source because eligibility/PIT/PnL
and causality gates remain FALSE. STOP_ERROR exit2 for tampering.
No production scanner, LINE, Kronos, brokerage, secrets or user
hourly/two-hour automation schedules altered.
