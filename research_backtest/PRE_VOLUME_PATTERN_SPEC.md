# Phase 3 — pre-volume pattern rulebook (fixture-only)

**Safety gate:** this module currently accepts only \`stock_id=SYNTHETIC\`
fixtures. It does NOT analyze FinMind data or produce backtested returns,
orders, portfolio weights, LINE messages, or economic-performance claims.
Previous historical QA gates remain \`NOT_VERIFIED\`.

## Shared event clock

- Require **at least 500 observations before T**.
- At **T close**, the bar must be red (\`close > open\`) and T's volume
  must be at least **2× any one of the T−1-only** denominators: previous
  session, mean of the preceding five sessions, or mean of the preceding
  sixty sessions. Zero denominator does not count as infinite volume.
- Every price-pattern feature is frozen **as of T−1**, with no T or
  T+1 price/high/low information. T is used only for confirmation.
- Synthetic calendar dates are not claims of actual TWSE/TPEX sessions.
  Thresholds below are **hypotheses to test**, not optimized parameters.

## Pattern labels

| Label | T−1-only rule |
|---|---|
| \`low_base\` | Last 20 bars' high/low range <=12%; T−1 close in bottom 35% of preceding 120-bar high/low; close <=1.05×60-day average close |
| \`spring_reclaim\` | T−1 low sweeps below the minimum low of the 20 earlier sessions; T−1 closes back above that level and above its open |
| \`bullish_fvg\` | Three-bar gap ending T−1: T−1 low exceeds T−3 high by at least 0.25% |
| \`prior_20d_breakout\` | T−1 close exceeds max high of the 20 preceding sessions |
| \`prior_52w_breakout\` | T−1 close exceeds max high of 252 preceding observations, NOT a historical/all-time high |
| \`breakout_momentum\` | T−1 close > MA20 > MA60, five-session change is 4%–12% |
| \`support_resistance_flip\` | T−2 close breaks above max high of its 20 earlier bars; T−1 low retests within ±1% of that resistance and closes at or above it |

Labels can overlap; they are independent booleans, not an ordered or
mutually exclusive classifier. The original scanner's other pattern
definitions have **not** been modified or redefined.

## Next evidence gates before real data

1. Verify historical listed/delisted ordinary-stock identity (including
   code reuse and T-date membership) against TWSE/TPEX.
2. Verify market-specific official trading calendars, trading halts,
   and historical missingness against independent evidence.
3. Adjust or explicitly exclude dividend/split/capital reduction periods;
   distinguish announcement and effective timestamps.
4. Validate independent price/volume coverage, point-in-time availability,
   and provider data licensing/retention.
5. Once gates pass, replay immutable snapshots and only then run
   T+1/T+3/T+5/T+10 net-of-cost return and risk studies with a
   non-event control cohort, liquidity strata, period splits and
   out-of-sample validation.

No unsupervised all-market GitHub Actions schedule, brokerage integration,
or Google Drive backup is enabled by this PR.
