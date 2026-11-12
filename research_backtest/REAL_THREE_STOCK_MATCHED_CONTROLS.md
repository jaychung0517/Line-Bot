# Real-sample, strictly limited T-1-pattern matched red-K controls

This is not a causal or tradable strategy study. Only 2330/2317/2603
selected large-cap survivors, 192 known red-volume events after 2023,
4978 valid raw daily bars since 2020; source is one previously saved
PRIVATE FinMind Free noncommercial archive, GitHub run 43159467288.
No new market HTTP requests or raw provider data redistribution.
All six original individual file SHA256s, actual 192 events and seven
T-1-only pattern features are independently rechecked.

Each volume event is matched independently for ALL_EVENTS and each
of seven overlapping T-1 price-pattern groups. Candidate controls:
same ticker, Gregorian year, red T candle, no T-close V1/V5/V60 2x
volume event, same T-1 pattern for named groups (all-events
unconstrained), within 63 observed stock-bars. Controls within
10 observed bars of ANY recorded spike are excluded. Require 500
pre-T price bars and complete 10 forward observed bars in candidate
sample, but DO NOT use forward prices for choosing a control. Choose
nearest date deterministically, earlier date on ties, and do not
reuse a control WITHIN a group. Different groups may reuse.
This time window was chosen after inspecting the prior pilot and is
EXPLORATORY, not locked prospective validation. Future-dated
controls are allowed for retrospective comparison, not live trading.

Keep every unpaired source signal in the result as UNMATCHED or
T+3-RIGHT-CENSORED, report group coverage and matched-pair denominators.
Report event minus control hypothetical UNFILLED T+1 observed stock
open through T+1/3/5/10 observed close, separately the 0.38%
transaction fee-only sensitivity for both sides. No independent
exchange-session calendar, all corporate actions, investor-specific
permissions, execution constraints or adjusted prices. Controls'
corporate-action risk status unknown. Control matching does not remove
all stock/market/momentum confounding, clustered returns, repeated
events, multiple testing, sample-selection, survivor or data-mining bias.

Always STOP_REVIEW_REQUIRED exit 3 on replay-valid source and
errors=[]; tamper -> STOP_ERROR exit 2. No market-wide profitability
or PIT claims, production scanner/LINE/Kronos/order changes.
