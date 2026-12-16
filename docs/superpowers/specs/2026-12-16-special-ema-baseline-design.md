# Yang Yun-Hsiang Special EMA Long/Short Swing Method｜Daily Baseline Backtest Design (2026-12-16, all details confirmed by the user)

> Basis: the user's "楊雲翔特殊EMA長短波段交易手冊" (sections 2, 3, 9, 10) and "特殊EMA與標準EMA等效換算報告".
> Items marked 〔Claude 決定〕 were filled in by the author where the handbook was silent; the user has seen and approved them.

## 1. Purpose

Answer one question: **apply this method's mechanical skeleton (EMA filter + long/short half-split + trailing stop + re-entry) mechanically to Taiwan individual stocks and the market index; after costs, is it better than buy-and-hold?**
If the skeleton has no edge, capital allocation and parameter tuning are not worth doing; any edge could then only come from his subjective stock picking.

## 2. Goals, Non-goals, Anti-goals

**Goals**
- Individual stocks: one independent account per stock (user chose approach A), compared with buy-and-hold of the same stock.
- Index: TAIEX signal, traded via TX futures (long+short, long only, short only) and 0050 (long only), compared with buy-and-hold 0050, the B trend filter, and cash.
- Short-leg trailing stop: one baseline version plus one "stepped tightening" version.
- Write the "effective" criteria before running; they cannot change after the run.

**Non-goals**
- No capital-portfolio simulation (10 slots, long/short pools at half each): the user decided to see whether the strategy works first.
- No 30-min or 5-min bars: FinMind is at registered tier and cannot fetch minute bars. Conclusions apply to the daily version only; the course's main 30-min stock system is not verified this time.
- No subjective stock baskets (only long / only short / both ways), no parameter bucketing, no parameter tuning.
- No changes to the production stock scanner, LINE, the shadow scan schedule, or Secrets.

**Anti-goals (count as failure even if the program runs)**
- Using any data from after the signal time.
- Changing the criteria or switching parameters after seeing results.
- Reporting only good-looking versions or periods.

## 3. Data

| Item | Content |
|---|---|
| Individual daily bars | `research-v2-dataset` artifact #15448059659 `stock_daily.parquet` (SHA256 `3b8db552…f08016`); 2,087 ordinary shares, 2016-01-04 to 2026-11-13; backed up to Drive「research-v2-dataset_個股日K備份_20261216」(14 split parts) |
| Corporate actions | `research_v2/data/adj_factors.parquet` (official ex-rights/ex-dividend, capital reductions, splits); prices backward-adjusted with `research_v2.corporate_actions.adjusted_prices` |
| Index | Re-downloaded from FinMind with `research_index.fetch` through 2026-12-15: TAIEX OHLC (from 1999), total return index, 0050 with dividends, TX futures all contract months (from 1998) |
| Known limitations | Survivorship bias (46 of 148 stocks delisted after 2016 have no price data); before 0050 listed (2003-06-30), simulated from the index (see 6.2); no historical securities-borrowing availability or cost data |

## 4. Shared Rules (stocks and index use the same engine)

### 4.1 Special EMA
- `EMA_t = (P_t + 22 × EMA_{t−1}) / 23` (K = 1/23, equals standard EMA45). Starting value = first close.
- The first 69 bars (3 × 23) are warmup only; no trading.

### 4.2 Direction confirmation (handbook ch. 2, close only)
- Bull confirmed: close ≥ EMA×1.03; or two consecutive closes both ≥ EMA×1.01.
- Bear confirmed: close ≤ EMA×0.97; or two consecutive closes both ≤ EMA×0.99.
- Direction state starts at "undetermined" and turns bull/bear when confirmed; a same-direction confirmation does not change state; the ±1% band does nothing.
- **Act only on direction flips** 〔Claude 決定〕: the state is tracked from bar 1, but new positions open only on a flip that happens after warmup and after the account starts. If the trend is already up at warmup end, wait for the next flip, no mid-trend chasing.

### 4.3 Execution
- Close confirms → **next-day open** fills. Both long and short legs (half of the account each) enter together.
- Opposite flip → both legs exit at next-day open; in the both-ways version, reverse into the opposite direction at the same moment.
- Unfillable → order carries over to the next tradable day 〔Claude 決定〕: buys (long entry, short cover) are not filled when the day opens limit-up (open ≥ prior close × 1.095); sells (long exit, short entry) are not filled when the day opens limit-down (open ≤ prior close × 0.905); no trades/no bar that day → carry over. The pending order is cancelled if an opposite flip happens before it fills. The index and TX have no price limits.

### 4.4 Short leg: trailing stop (handbook 3.2)
- Activates when the intraday high reaches entry × 1.10 (short: intraday low reaches entry × 0.90).
- After activation, track the highest high since entry; exit price = entry + (1 − give-back ratio) × (highest − entry). Short side symmetric.
- **Conservative intraday ordering for daily bars** 〔Claude 決定〕: each day, first check exit using "the high through the prior day": open already below the exit price → exit at the open; low touches the exit price → exit at the exit price. Only after that, update the highest high and the activation state with that day's high. A day that activates cannot also exit that same day.
- Give-back ratio:
  - **Baseline**: fixed 30%.
  - **Stepped tightening** (user-added): peak gain 10% to under 20% → 30%; 20% to under 25% → 25%; 25% and above → 20%. The exit price only moves up.
- Before activation, the short leg exits together with the long leg only on an opposite flip.

### 4.5 Short leg: re-entry (handbook 3.3, strict version)
- After the short leg exits on the trailing stop and the direction has not flipped: on some day k (k ≥ exit day), low ≤ EMA×1.01 (pulled back into the +1% zone); then on a later day m > k, close ≥ EMA×1.02 → buy back at day m+1 open, using all the short leg's current capital.
- Short side symmetric: high ≥ EMA×0.99, then close ≤ EMA×0.98.
- If an opposite flip happens before re-entry, the wait is cancelled. Multiple cycles allowed. After re-entry, the trailing stop recalculates from the new entry price.

### 4.6 Account accounting 〔Claude 決定〕
- Account starts at 1; long and short legs each hold 0.5 and compound separately (net worth computed as: cash + shares × price; short = sale proceeds − shares × price).
- Idle cash earns 1% a year (same as the earlier index study); short stock positions earn no interest; for TX the leg net worth is all held as cash at 1%, with notional = leg net worth at entry (1x, no extra leverage).
- If a position is still open on the last data day, close it at that day's close.

### 4.7 Costs
| Instrument | Main scenario | Conservative scenario |
|---|---|---|
| Individual stocks | Commission 0.1425% × 0.28 each side; securities transaction tax 0.3% (long exit, short entry); short-sell borrowing fee 0.08% | Full commission 0.1425% + 1 tick slippage each side for buy and sell |
| 0050 | Commission 0.1425% × 0.28 each side; ETF tax 0.1% | Full commission + 1 tick slippage each side (ETF ticks) |
| TX futures | 0.014% of notional per trade (futures transaction tax + slippage, same as earlier index study); rollover days while holding also charge two trades | Doubled |

Prices for signals and returns use backward-adjusted prices (the ratio-based filter and percentage stops are unaffected by adjustment); limit-up/limit-down checks and ticks use the original prices.

## 5. Individual Stocks

### 5.1 Scope and data handling
- 2,087 ordinary shares, 2016-01-04 to 2026-11-13; ETFs and depositary receipts excluded.
- Bars dropped 〔Claude 決定〕: zero volume, any price 0, OHLC contradictions, emerging-board periods (V2 flags F_NO_TRADE, F_ZERO_PRICE, F_OHLC, F_EMERGING). Other gaps (e.g. suspensions) hold the position across them; the price jump counts in full.
- Liquidity: every new entry (including re-entry) requires average volume ≥ 1,000,000 shares over the 5 bars up to and including the signal day (same threshold as the mainline study); not met → skip this flip.
- Stocks with fewer than 69 + 250 tradable bars are not counted in the "beats buy-and-hold" proportion (window too short), but their trades are still in the per-trade statistics 〔Claude 決定〕.
- Delisting: if the data ends while holding, close at the last close with costs.

### 5.2 Versions
{both ways (handbook baseline), long only} × {baseline give-back, stepped tightening} × {main, conservative costs} = 8 per stock.

### 5.3 Benchmark
Buy-and-hold of the same stock: buy at the next-day open after warmup, hold to the last bar's close (adjusted prices, dividends included), same costs.

## 6. Index

### 6.1 Signal and period
- TAIEX price index daily close, special EMA23, rules as in section 4; data from 1999-01 for warmup, accounts start 2000-01-04, through 2026-12-15.
- Direction and re-entry use TAIEX OHLC; short-leg +10% activation and give-back use the held instrument's own prices (that's where P&L is booked).

### 6.2 Instruments
- **TX futures**: front-month continuous series built from the day session (`trading_session = position`) of month contracts; continuous O/H/L/C = front-contract prices × that day's chain factor (keeps close-to-close returns of the same contract on rollover days). Three versions: both ways, long only, short only.
- **0050 long only**: adjusted O/H/L/C with dividends; before listing (2003-06-30) synthesized from TAIEX OHLC × cumulative factor (adds dividend assumption 3.4%/yr − fee 0.43%/yr, same as the earlier study).

### 6.3 Versions
{TX both ways, TX long only, TX short only, 0050 long only} × {baseline, stepped} × {main, conservative} = 16.

### 6.4 Benchmarks
Buy-and-hold 0050 (from 2000-01-04); B trend filter (re-run of the earlier `research_index` code: below EMA60 by more than 2% → all cash, back above by 2% → buy; executes at T+1 close, noted in the report); cash.

## 7. "Effective" criteria (fixed before running)

Judged under main costs, with the **both-ways baseline give-back** version as the main verdict; other versions get the same criteria as reference.

**Individual stocks: both must hold to count as effective**
- (a) Mean per-trade net return > 0 (each leg's open-to-close counts as one trade, by entry date), holding in both 2016–2021 and 2022–2026.
- (b) More than half the stocks have account "annualized return ÷ |max drawdown|" (MAR) above their own buy-and-hold.

**Index: both must hold to count as effective** (main verdict: TX both ways)
- (a) Mean per-trade net return > 0, holding in both 2000–2012 and 2013–2026.
- (b) Full-period MAR beats buy-and-hold 0050.
- 2022 onward (after the course was published) is listed separately and not part of the criteria.

## 8. Report contents

- Verdict: whether each version passes (a) and (b).
- Individual stocks: per-stock distribution of annualized return, max drawdown, MAR, time in market (median, quartiles), proportion beating buy-and-hold; per-trade by leg (long leg / short leg first entry / short leg re-entry) × direction: count, win rate, mean, median, payoff ratio, profit factor, average holding days; split by half and by year; yearly "all accounts equal-weight average return" vs buy-and-hold average.
- Index: curve metrics for each version and benchmark (annualized, max drawdown, MAR, worst year, time in market), per-year returns, per-trade statistics, the four segments 2000–02 / 2003–09 / 2010–19 / 2020–26.
- Limitations: daily only, survivorship bias, borrowing assumption, 0050 synthesized before listing, B filter executes at different times.

## 9. Code and outputs

- New package `research_ema/` (same style as `research_index/`): `engine.py` (EMA, direction, single-instrument simulation, costs, metrics), `stocks.py`, `index.py`, `report.py`, plus tests.
- Per-trade and per-stock detail contain FinMind-licensed derived data: kept local and on Drive only, **not committed to GitHub**; the repo gets code, tests, design, and the summary report (`research_ema/reports/`).
