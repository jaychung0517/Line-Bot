# First ACTUAL historical price-pattern evidence: 192 FinMind events, 3 preselected stocks

This is intentionally not the requested 2006–2025 unbiased full-market
backtest. But unlike the prior synthetic fixture labs and six market-day
source probes, it **does analyze real historical price sequences**.

## Fixed provenance — no new market requests
- Existing private GitHub Actions public API probe
  [run #43159467288](https://github.com/jaychung0517/Line-Bot/actions/runs/43159467288)
  previously downloaded FinMind per-symbol TaiwanStockPrice and
  TaiwanStockDividendResult QA data; artifact
  \`tw-volume-pr-public-probe-43159467288\` ZIP original SHA256
  \`4366ec009942d4636a19ee8223c3102983f4773372e4332ec4309bd990ea57cd\`.
- 2330: 1662 valid raw/unadjusted daily bars, 36 verified T-close
  volume spike events in 2023–2026.
- 2317: 1661 valid bars, 67 events, **one original invalid zero-OHLCV
  2025-07-30 row excluded** (separate known trading-halt report).
- 2603: 1655 valid bars, 89 events (and known 2022 capital-reduction
  trading halt in preceding warm-up).
- Total 4978 valid bars, 192 source-confirmed events; 9 labeled
  near *some* provider dividend action record, 183 marked
  \`clear_in_list\` (which does NOT prove no other corporate action).
- 2020 start supports >=500 observed prior bars. Event evaluation
  begins 2023-01-01, series ends 2026-11-06. T close red,
  volume >=2x any PRIOR T-1, T-5, T-60 mean, no contemporary
  red bar/volume cheating in T-1 pattern features.
- Fixed SHA256 for all 6 original files, reparse all bar OHLCV dates,
  independently recompute all 192 event dates from source bars,
  compare source event volume/open/close, derive seven T-1 patterns,
  classify missing forward bars as RIGHT CENSORED not zero.
- Pattern definitions EXACTLY the existing fixture-only research
  thresholds but implemented as a separately labeled observational
  analysis. Existing synthetic model remains fixture-only.

## Ex-post descriptive measurements only
For all events and each of 7 (possibly overlapping) T-1 patterns,
report numbers, by-stock sample count, observed and right-censored counts
for 1,3,5,10 following observed *ticker-bars*. Describe gross percent
change from **hypothetical, unfilled T+1 open to T+H close**,
its median, positive fraction, and a sensitivity scenario subtracting
0.38% roundtrip via multiplicative model. The cost scenario is NOT
verified net trading PnL. Next observed ticker bar can skip suspensions,
and exchange daily calendars and actual order fills are not verified.
No PnL, no win-rate edge claim, no causal uplift or recommendation:
a small nonrandom three-company sample is severely exposed to sector,
year, overlapping event dates, corporate actions, investor eligibility,
survivorship and multiple testing biases. Small patterns with n<20
must never be portrayed as reliable profitability evidence.

The FinMind Free API currently is **noncommercial only** according to
https://finmind.github.io/Pricing/ . This workflow makes NO new
FinMind/market HTTP calls, stores no raw FinMind CSVs in new artifacts,
and produces only internal/private noncommercial research derivatives.
Do not republish or sell provider data or assert commercial reuse rights
without an appropriate FinMind license. All full-market issuer-day,
calendar, corporate-action adjustment, PIT and executability gates
remain FALSE. Valid archives exit STOP_REVIEW_REQUIRED 3; tampering
STOP_ERROR 2, both block any trading use.

No change to existing production scanner, LINE, Kronos, investor
accounts, broker order routing, or existing automations.
