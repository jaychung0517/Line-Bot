# Preregistered issuer-equal and era sensitivity for historical 1,900 confirmed red+2x source events

The goal is to prevent misleading conclusions from treating thousands of events on just 15 historical ticker codes as thousands of independent stocks, and to check whether a tiny number of ticker histories, source years, or extreme outcomes generated apparent FVG gains. This is the next step **AFTER** [full 1900 original source aggregate PR #102](https://github.com/jaychung0517/Line-Bot/pull/102), not another market data fetch or production scanner change.

## Exact immutable owner-private original source and permissions

Reuse **two already-authorized owner-private and SHA-frozen FinMind Free NONCOMMERCIAL derived archives**, never access FinMind/Fugle/TWSE/TPEx HTTP at runtime:
- Original 16 historical exit-selected code episodes / exact 2,232 original T redK plus V1/V5/V60>=2x source confirmed events / 1,900 strictly source-QA-priced T with T+10 coverage / original seven pre-T patterns, original T+1/T+3/T+5 unadjusted `(C_{T+H}/O_{T+1}-1)` gross future source-price observations: GitHub Artifact #13942492513, ZIP SHA256 `c47f792d3e7cb14be0296f9950eb32e3168304c0ccd6d8cc8d90294dd0290b24`. Use exact existing `historic_sixteen_outlier_robustness.archive()`, which independently rechecks the archive's manifest, original source ZIP SHA, paired CSV digests and STOP_REVIEW_REQUIRED gates.
- Original source-observed 23 disputed Saturday date ledger and 72 original 2,232 calendar-sensitive signal T keys from Artifact #13993494627, ZIP SHA256 `c25e0ca77eff80103d0a41bb04eead10b7b73e38fbb7c1e52262ebac8cf0c1a7`. These are NOT official historic exchange venue session proofs; enforce false venue/order-certification flags and do not treat XTAI candidate dates as official open/closed.

**Original sample scope MUST be disclosed:** 1,900 strict event T cover **15 historical ticker-code labels** (not PIT-confirmed legal issuer identities); 578 events dated 2017-05-15 onwards cover **just 7 codes**. Of those, 2017–2019 has **365** events in seven codes; 2020–2023 has **213** events in **four** codes. Source price episodes stop in 2023; nothing in these samples covers the all-ordinary-share 2017–2026 TWSE/TPEx historical and delisted PIT registry, and many capital reductions, stock dividends and cash entitlements are unadjusted.

## Frozen study design

Using the **original pre-T source event identity and unchanged labels**, define five periods:
1. ALL_OBSERVED_SOURCE_2006_2023 (all original 1,900 strict records)
2. PRE_2017_05_15 (original 1,322 strict records)
3. FROM_2017_05_15 (578 strict, 7 ticker-code labels)
4. ERA_2017_2019 (365 strict, 7 code labels)
5. ERA_2020_2023 (213 strict, 4 code labels)

Cross with the two **source-only, EX-POST** calendar-risk masks (all source records vs excluding original 72 candidate risk keys), two PRE-REGISTERED ORIGINAL event de-cluster gaps **0, 10** source-stock rows, the **existing overlapping seven pre-T-1 pattern labels plus overall**, and T+1/3/5 observed source rows. Total 5×2×2×8×3 = **480 aggregate CSV cells**; never emit per-issuer or per-event individual returns, dates or confidential original raw price data.

For each cell with **at least 20 priced events AND at least three historical code labels**, report:
- Event-weighted unadjusted gross mean, median, symmetric 10% trimmed mean;
- **Equal historical stock-code weight**: average of each code's own event mean, in contrast to letting highly signalled codes dominate;
- **Equal code×calendar-year cluster weight**: average over source code/year subgroup means, to reveal time concentration; code/year clusters are exploratory and neither statistically independent nor an investible equal-weight trading portfolio;
- Number of codes with positive gross mean, event-positive fraction, largest source code's fraction of cell events, **leave-one-code-out** event-weighted and code-equal min/max source-gross mean sensitivity.

For n<20 or fewer than 3 ticker codes, suppress all mean/positive/LOO outcomes and display only source counts. Never pretend a single rare pattern in one issuer is statistically validated, or equate a T+1 historical open with a fillable order, or equate a positive unadjusted gross price response with after-tax/fee realized trade profitability. Original 2017–2023 era splits were not prospective OOS holdouts; do not claim honest chronological OOS.

## Pre-existing empirical reason to test ticker-year dependence

Recomputing the SHA-verified source ledger directly BEFORE any new code:
- All original **1,900** strict events T+1/3/5 event-weighted gross means roughly **-0.218%/-0.340%/-0.491%**; equal-code means **-0.202%/-0.414%/-0.594%**. Both weightings are negative.
- 2017-05-15+ **578** strict original events event-weighted **-0.273%/-0.375%/-0.648%** vs equal-code **-0.320%/-0.339%/-0.599%**.
- Frozen bullish FVG **315** strict source events T+5 **event-weighted +0.186%**, but source **10%-trimmed -0.583%** and equal-code mean approximately **-0.005%**; apparent positive mean is not a convincing robust source-signal benefit. FVG is a previously frozen pre-T label, not chosen on this outcome to be deployed live.
- The two retrospective eras differ in ticker composition: 2017–2019 has 365 events/seven code labels and 2020–2023 has only 213 events/four labels. Any period comparison is confounded by composition and omitted 2024–2026 periods.

## Safety / research quality gates

Every original 2,232 event key must still match the original Saturday source archive and all 1,900 strict source rows and seven pre-T labels. No new provider network calls, no personal Fugle API token usage, no raw original price re-upload, no trade execution, no changes to immutable original 2,232 signals or existing matched control ledgers. The existing production `pattern_scanner_stage1_integrated.py`, `.github/workflows/stock_scanner_integrated.yml`, LINE, Kronos, cron and user's hourly monitor/two-hour report must not change.

Only source aggregate output CSV, manifest and FAIL-CLOSED `STOP_REVIEW_REQUIRED` quality gate may be uploaded to **GitHub owner-private research Artifact**, and then backed up as *derived-only*, owner-private to existing Google Drive `TW_Stock_Volume_Backtest`. Independently restore both original pinned ZIPs and verify every derived output byte in a second job. This evidence is NOT a complete market 10-year licensed source, issuer PIT, official calendar, corporate action adjustment, cash/order-fill simulator, after-cost OOS performance or a right to commercialize original market data.

**Next critical full-market dependency remains unresolved**: user-owned licensed 2017–2026 TWSE/TPEx ordinary-share including delisted PIT pricing rights and durable private archival, issuer/capital distributions, venue sessions including the 23 disputed historical Saturdays, and executable portfolio backtest. Free Fugle basic one-ticker 160-bar live test success is not a blanket permission to fetch 2,000 tickers × 10 years automatically.
