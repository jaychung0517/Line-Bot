# Real-data clustering sensitivity of 192 volume events; not investable PnL

Independent offline archive replay of two previously saved PRIVATE GitHub
artifacts: original FinMind Free NONCOMMERCIAL three-stock OHLCV from
run 43159467288 and 192-event same-year matched no-volume red-K controls
from run 43164579176. SIX original input price/event file SHA256s AND
the original matched control CSV+manifest immutable hashes, 192 source
events and all 320 prior group-rows are checked and independently derived.
No new market HTTP and NO redistribution of raw FinMind price CSV.

Exploratory, **chosen after inspecting outcomes**, NOT pre-registered:
For each stock 2330/2317/2603, sort ALL signal dates and retain earliest
spike until next is more than 5/10/20 observed ticker-bars later. Include
0-bar baseline as a reference. Event retention does NOT depend on pattern,
matching, realized returns or future prices. The same selected global
event cohort is applied to each of 7 T-1 pattern groups and ALL_EVENTS.
Prior non-volume control assignments are NOT rematched. Preserve counts
of retained, excluded as repeated, unmatched, and T+3-censored.

Report hypothetical UNFILLED T+1 observed bar open to T+1/3/5/10 close
gross event-minus-control percentages, paired counts, means, medians,
and stock-year leave-one-cluster-out means. LOO is an INFLUENCE check,
NOT a confidence interval or a statistical independence proof.
The original events themselves can share future return bars; market/
sector trends, controls and other confounders are not fully matched.
The sample was handpicked, covers only 2023-2026 event years, and
ordinary-share issuer-day PIT, all-market delisted coverage, exchange
session/halts, corporate actions and executable fills remain UNKNOWN.

Different embargo choices and pattern groups are multiple comparisons.
Do not choose a window because it has highest mean or promote to
live production. An observed sign flip is fragility, not proof of
negative causal effects. Future priority is a much broader permitted
historical issuer universe, validated adjustment and preregistered
truly unseen out-of-sample with market-adjusted controls.

On valid archival replay, fail-closed STOP_REVIEW_REQUIRED exit 3 with
errors=[]; source/derived mismatch STOP_ERROR exit 2. No modification
of the production scanner, LINE, Kronos, user automations or trading.
