# Special EMA long/short swing daily baseline backtest implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mechanically backtest Yang Yun-Hsiang's special EMA23 long/short swing skeleton on Taiwan daily bars for individual stocks (one independent account per stock) and the index (TX futures / 0050), and judge "effective" against pre-written criteria.

**Architecture:** `research_ema/engine.py` is a pure-function single-instrument simulator (EMA, direction flips, two-leg state machine, costs, metrics); `stocks.py` and `index.py` each prepare aligned arrays and run every version; `report.py` produces the verdict and Markdown report. Detail data stays in the local output folder and is not committed.

**Tech Stack:** Python 3.13, numpy, pandas, pyarrow (read parquet), multiprocessing; tests use pytest.

**Spec:** `docs/superpowers/specs/2026-12-16-special-ema-baseline-design.md`

## Global Constraints

- Special EMA: `EMA_t = (P_t + 22·EMA_{t−1})/23`, initial value = first close; warmup 69 bars.
- Filter: bull = close ≥ EMA×1.03 or two consecutive ≥ EMA×1.01; bear = close ≤ EMA×0.97 or two consecutive ≤ EMA×0.99; only flips open positions.
- Close confirms, fill at next day's open; long leg and short leg are 0.5 each, compounding independently.
- Short-leg trailing: activate at +10% (short side −10%); fixed 30% giveback; stepped: <20% → 30%, 20–25% → 25%, ≥25% → 20%.
- Re-entry (strict): low ≤ EMA×1.01, then a later bar closes ≥ EMA×1.02 → next day's open (short side: high ≥ EMA×0.99, close ≤ EMA×0.98).
- Price-limit carry-forward: buy blocked when open ≥ prior close×1.095; sell blocked when open ≤ prior close×0.905.
- Stock costs: main fee 0.001425×0.28, tax 0.003, borrow 0.0008, slippage 0; conservative fee 0.001425, slippage 1 tick. 0050: tax 0.001. TX: 0.00014 per side (conservative 0.00028); on roll days while holding, charge 2 sides.
- Idle cash earns 1%/yr (/252 per bar); stock and 0050 positions earn no interest; TX leg equity earns interest throughout.
- Stock liquidity: avg volume over 5 bars up to the signal day ≥ 1,000,000 shares to enter (re-entries included).
- FinMind-derived detail data is not committed to GitHub.

## Review Focus

1. A flip happens while the previous flip's order is still unfilled (blocked by the price limit): the order should be replaced by the new target; it must not fill the stale order. → Task 2 `test_pending_replaced_by_opposite_flip`
2. On the bar where the short leg's trailing exit fires, the direction flips again by the close: the short leg exits only once, and the long leg exits at the next open. → Task 2 `test_trail_exit_then_flip_same_day`
3. On the same day the gain first reaches +10% and then falls back: cannot activate and exit on the same day. → Task 2 `test_activation_day_cannot_exit`
4. Short position where price more than doubles (equity can go negative): the curve must not throw; the trade is recorded faithfully. → Task 2 `test_short_loss_beyond_equity_recorded`
5. Data ends while still holding (delisting/period end): close at the last close and deduct costs, reason "end". → Task 2 `test_close_at_end`

---

### Task 1: EMA, direction confirmation and flips

**Files:**
- Create: `research_ema/__init__.py`, `research_ema/engine.py`
- Test: `research_ema/test_engine.py`

**Interfaces:**
- Produces: `special_ema(x: np.ndarray, n: int = 23) -> np.ndarray`; `confirmations(c, e) -> tuple[np.ndarray, np.ndarray]` (bull, bear boolean arrays); `flips(bull, bear, start: int) -> np.ndarray` (int8: +1 means flipped to bull on that bar, −1 to bear, 0 none; direction state tracked from bar 0, but only bars t ≥ start report a flip).

- [ ] **Step 1: Write the failing tests**
```python
def test_special_ema_equals_standard_2n_minus_1():
    x = np.array([100, 102, 101, 105, 103, 108, 107, 110, 109, 112.0])
    assert np.allclose(special_ema(x, 67), pd.Series(x).ewm(span=133, adjust=False).mean())
    assert special_ema(x, 67)[1] == pytest.approx(100.029851, abs=1e-6)   # equivalence report §4

def test_confirmations_single_3pct_and_two_bar_1pct():
    e = np.full(4, 100.0)
    bull, bear = confirmations(np.array([103.0, 101.5, 101.0, 100.5]), e)
    assert bull.tolist() == [True, True, True, False]   # bar 2 = 2 bars ≥1.01 in a row; bar 3 below 1.01
    bull, bear = confirmations(np.array([99.5, 99.0, 98.9, 96.9]), e)
    assert bear.tolist() == [False, False, True, True]

def test_flips_only_on_state_change_and_after_start():
    bull = np.array([1, 0, 1, 0, 0, 0], bool); bear = np.array([0, 0, 0, 1, 1, 0], bool)
    assert flips(bull, bear, start=0).tolist() == [1, 0, 0, -1, 0, 0]
    assert flips(bull, bear, start=1).tolist() == [0, 0, 0, -1, 0, 0]  # bar 0 flip happened during warmup, not reported
```
- [ ] **Step 2:** `python -m pytest research_ema/test_engine.py -q` → FAIL (module missing)
- [ ] **Step 3:** Implement the three functions (loop recursion for EMA; confirmations vectorized with shift; flips loops over state).
- [ ] **Step 4:** Run tests → PASS
- [ ] **Step 5:** Commit `research_ema: special EMA and direction filter`

### Task 2: Single-instrument two-leg simulator

**Files:**
- Modify: `research_ema/engine.py`
- Test: `research_ema/test_engine.py`

**Interfaces:**
- Consumes: Task 1 `special_ema`, `confirmations`, `flips`.
- Produces:
```python
@dataclass(frozen=True)
class Costs: fee: float; sell_tax: float = 0.0; borrow: float = 0.0; slip_ticks: int = 0; fut: float = 0.0
@dataclass(frozen=True)
class Rules: mode: str = "both"            # "both" | "long" | "short"
             giveback: str = "base"        # "base" | "step"
             price_limit: bool = True
             cash_rate: float = 0.01
             margin_interest: bool = False # True for TX: leg equity always earns interest
@dataclass
class Bars: date: np.ndarray; o; h; l; c        # instrument prices (adjusted)
            sc; sh; sl                        # signal-series close/high/low (stocks = same as instrument; index = TAIEX)
            tick: np.ndarray                  # tick size per bar in adjusted price terms
            can_enter: np.ndarray             # bool, signal bar meets liquidity
            roll: np.ndarray                  # bool, TX roll day
def giveback_ratio(peak_gain: float, scheme: str) -> float
def simulate(b: Bars, start: int, rules: Rules, costs: Costs, n: int = 23) -> tuple[np.ndarray, list[dict]]
```
  `simulate` returns: equity (close values from bar start to the last bar, equity[0]=1.0) and the trade list. Each trade dict:
  `leg` ("hold" = long leg / "swing" = short leg), `kind` ("first" / "reentry"), `side` (+1/−1), `entry_date`, `exit_date`, `entry_px`, `exit_px`, `net_pct` (that leg's net worth change % from entry to exit, costs included), `bars`, `reason` ("flip" / "trail" / "end").

- [ ] **Step 1: Write the failing tests** (hand-built bar series, `sc=c, sh=h, sl=l`, tick=0.01, `can_enter` all True, `Costs(fee=0)` unless stated otherwise; helpers `mk(o,h,l,c)` and `force(e)` let tests control flips by patching `special_ema` to a constant EMA=100)
```python
def test_flip_long_enters_both_legs_next_open():           # bar 3 close 103.5 → bar 4 open 104 entry for both legs
def test_giveback_ratio_steps():
    assert giveback_ratio(0.15, "step") == 0.30 and giveback_ratio(0.22, "step") == 0.25
    assert giveback_ratio(0.30, "step") == 0.20 and giveback_ratio(0.30, "base") == 0.30
def test_trail_exit_base_30pct():                          # entry 100, high 130 → later low 120 touched → exit 121.0, reason "trail"
def test_trail_exit_step_at_124():                          # same path, giveback "step" → exit 124.0
def test_trail_gap_down_exits_at_open():                     # open 115 < trail 121 → exit 115
def test_activation_day_cannot_exit():                       # same day high 111 low 105: activated but no exit that day
def test_reentry_after_pullback_then_close_above_2pct():     # after trail exit, low ≤101, next bar close ≥102 → next open re-entry, kind "reentry"
def test_no_reentry_if_trigger_same_bar_as_pullback():
def test_opposite_flip_exits_both_and_reverses_in_both_mode():  # mode both → after exit, two short legs; mode long → flat
def test_short_only_mode_ignores_bull_entries():
def test_limit_up_open_blocks_buy_and_carries_over():          # bar open = prior close×1.10 → not filled, filled at next bar open
def test_pending_replaced_by_opposite_flip():
def test_trail_exit_then_flip_same_day():
def test_short_loss_beyond_equity_recorded():
def test_close_at_end():
def test_costs_long_round_trip():                              # fee 0.001, tax 0.003: buy 100 sell 110 → net_pct ≈ (110×(1−0.004) − 100×1.001)/(100×1.001)×100
def test_short_entry_pays_tax_and_borrow():
def test_tx_roll_cost_and_margin_interest():
def test_liquidity_blocks_entry_but_not_exit():
def test_idle_cash_interest():                                  # flat for 252 bars → equity ≈ 1.01
```
  Each test's assertions: trade count, `leg/kind/side/reason`, entry/exit price, `net_pct` (approx 1e-9), and the equity value on the key bar.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3: Implement** `giveback_ratio`, `simulate`. Process per bar t = start+1 … n−1 in order:
  1. Interest: a flat leg (or always, with `margin_interest`) `cash *= 1 + cash_rate/252`; on a TX roll day while holding, deduct 2×fut×notional.
  2. Open fills: pending flip target (applied to both legs) or pending re-entry (short leg); price-limit blocks carry forward (buy = long entry / short cover).
  3. Short-leg trailing exit (use previous bar's best price → then update best / activation with today's high/low).
  4. Close: compute `flips[t]` → set pending target (allowed by mode and `can_enter[t]` → that direction; otherwise 0); this replaces the old pending order and cancels re-entry waits; re-entry state machine (check trigger m > pullback bar first, then update pullback); mark-to-market.
  Unified leg accounting: on entry `units = equity/eff`, `eff = px + side·slip`; value = `cash + side·units·(price − eff)`; entry costs = notional×(fee + fut + [side<0]·(sell_tax+borrow)); exit costs = notional×(fee + fut + [side>0]·sell_tax); trailing uses the fill price without slippage. On the last bar, close everything at c[-1] (reason "end").
- [ ] **Step 4:** Run → PASS
- [ ] **Step 5:** Commit `research_ema: two-leg simulator (trailing, re-entry, price limits, costs)`

### Task 3: Curve and trade metrics, buy-and-hold

**Files:** Modify `research_ema/engine.py`; Test `research_ema/test_engine.py`

**Interfaces:**
- Produces: `buy_hold(b: Bars, start: int, costs: Costs) -> np.ndarray` (cash at bar start, buy at open of start+1, sell at the last close, both sides charged); `curve_metrics(dates, equity, in_market: np.ndarray|None=None) -> dict` keys `cagr, mdd, mar, final, exposure, years`; `yearly_returns(dates, equity) -> dict[str, float]`; `trade_stats(trades: pd.DataFrame) -> dict` keys `n, win, mean, median, payoff, pf, bars`.
  `simulate` additionally returns an in-market flag per bar: change the signature to `tuple[np.ndarray, np.ndarray, list[dict]]` (equity, in_market, trades), and update Task 2's tests accordingly.
- [ ] **Step 1:** Tests: `test_curve_metrics_cagr_mdd` (equity [1, 1.2, 0.9, 1.21] over 365.25 days → cagr 0.21, mdd −0.25, mar 0.84); `test_yearly_returns_chain`; `test_trade_stats_pf_payoff`; `test_buy_hold_costs`.
- [ ] **Step 2–4:** fail → implement (CAGR uses calendar days/365.25; mar = cagr/|mdd|, nan when mdd=0) → pass
- [ ] **Step 5:** Commit `research_ema: metrics and buy-and-hold`

### Task 4: Stock runner

**Files:** Create `research_ema/stocks.py`; Test `research_ema/test_stocks.py`

**Interfaces:**
- Consumes: `research_v2.mainline.events.load_panel(data_dir, factors)` (includes V2 flags), `research_v2.corporate_actions.adjusted_prices`, `research_v2.qa_rules.tick_of`, Tasks 1–3.
- Produces:
  - `VERSIONS: list[tuple[str, Rules, Costs]]`, names `f"{mode}_{giveback}_{cost}"`, mode ∈ {both, long}, giveback ∈ {base, step}, cost ∈ {main, cons}; 8 versions.
  - `clean_panel(panel) -> pd.DataFrame`: drop F_NO_TRADE / F_ZERO_PRICE / F_OHLC / F_EMERGING, add `adj_open..adj_close`, `tick_adj = tick_of(raw_open)×(adj_open/open)`, `liq = volume over the 5 bars up to today ≥ 1e6`.
  - `stock_bars(g: pd.DataFrame) -> Bars`
  - `run_stock(code: str, g: pd.DataFrame) -> tuple[list[dict], list[dict]]`: one row per version + `bh` (`code, version, start_date, end_date, bars, cagr, mdd, mar, final, exposure, eligible` where eligible = bars after warmup ≥ 250, plus yearly returns `y2016..y2026`) and all trades (with `code, version`). Stocks with fewer than 70 bars return empty.
  - `run_all(data_dir: Path, factors: Path, out: Path, jobs: int = 4, limit: int = 0) -> None`: writes `out/stocks_metrics.parquet`, `out/stocks_trades.parquet`, `out/stocks_manifest.json` (input SHA, stock count, elapsed time).
  - CLI: `python -m research_ema.stocks --data DIR --factors research_v2/data/adj_factors.parquet --out OUT [--jobs 4] [--limit N]`
- [ ] **Step 1:** Tests: `test_clean_panel_drops_flags_and_liquidity` (fake panel with one F_NO_TRADE row and low-volume rows); `test_run_stock_versions_and_bh_rows` (synthetic 400-bar uptrend → 9 rows, eligible True, `both_base_main` has trades).
- [ ] **Step 2–4:** fail → implement → pass
- [ ] **Step 5:** Run `--limit 30` smoke test, confirm output columns and reasonable elapsed time, then commit `research_ema: stock runner`

### Task 5: Index data and runner

**Files:** Create `research_ema/index.py`; Test `research_ema/test_index.py`

**Interfaces:**
- Consumes: `research_index.fetch.fetch(out: Path, end: str)`, `research_index.series.adjusted_etf`, `research_index.series.build`, `research_index.instruments.daily_returns` / `DIV_PRE2003` / `FEE_50`, `research_index.strategies.trend_filter`, `research_index.engine.simulate/metrics`, Tasks 1–3.
- Produces:
  - `tx_continuous(raw: Path) -> pd.DataFrame` columns `date, o, h, l, c, contract, roll` (day session, monthly contracts, front month; chained factor k_t = continuous close / front-month close, OHL × k_t).
  - `etf50_ohlc(raw: Path, taiex: pd.DataFrame) -> pd.DataFrame` columns `date, o, h, l, c, src` (adjusted for dividends/splits after listing; before listing TAIEX OHLC × cumulative (DIV_PRE2003 − FEE_50)/252 factor, scaled to the actual adjusted close on the listing date; src = "actual"/"sim").
  - `index_frame(raw: Path) -> pd.DataFrame`: TAIEX calendar, merges TX and 0050 (missing TX day: o=h=l=c=previous close, counted in QA).
  - `INDEX_VERSIONS`: {tx_both, tx_long, tx_short, e50_long} × {base, step} × {main, cons} = 16.
  - `run_index(raw: Path, out: Path, start_date="2000-01-04") -> None`: writes `index_metrics.csv` (each version + `bh_0050` + `b_filter` + `cash`, including yearly and 4-segment returns), `index_trades.csv`, `index_curves.parquet`, `index_qa.json`.
  - CLI: `python -m research_ema.index --raw RAW --out OUT [--fetch --end 2026-12-15]`
- [ ] **Step 1:** Tests: `test_tx_continuous_chain_on_roll` (two contracts, ratio ordering on roll day correct, `roll` True); `test_etf50_sim_splices_to_actual`; `test_index_versions_count == 16`.
- [ ] **Step 2–4:** fail → implement → pass
- [ ] **Step 5:** Commit `research_ema: index data and runner`

### Task 6: Verdict and report

**Files:** Create `research_ema/report.py`; Test `research_ema/test_report.py`; Output `research_ema/reports/special_ema_baseline_20261216.md`

**Interfaces:**
- Produces: `verdict_stocks(metrics: pd.DataFrame, trades: pd.DataFrame, version: str) -> dict` (`a_first, a_second` mean per-trade for each half, `a_pass`, `b_share` (share of eligible stocks whose MAR beats bh), `b_pass`, `effective`); `verdict_index(metrics, trades, version) -> dict` (two halves 2000–2012 / 2013–2026; b = MAR > bh_0050); `build_report(stocks_out: Path, index_out: Path) -> str`; CLI `python -m research_ema.report --stocks OUT --index OUT --md research_ema/reports/...`.
- [ ] **Step 1:** Tests: `test_verdict_stocks_halves_split_by_entry_date`; `test_verdict_b_share_eligible_only`; `test_verdict_index_requires_both`.
- [ ] **Step 2–4:** fail → implement (report content per spec §8: verdict table, per-stock distribution quartiles, trade stats by leg×kind×side, half/yearly, index curve and yearly tables, limitations) → pass
- [ ] **Step 5:** Commit `research_ema: verdict and report`

### Task 7: Full run, verification, report

- [ ] **Step 1:** Install pyarrow; extract the dataset to scratch; run all stocks with `--jobs 4`; fetch index data and run.
- [ ] **Step 2:** Spot checks: pick 2330 and one bearish stock, take 3 trades each, and hand-check entry/exit dates against EMA, flips, and trailing prices; reconcile the index TX buy-and-hold against the earlier study's TX curve; check how many limit-up/limit-down carry-forwards occurred.
- [ ] **Step 3:** Produce the report, commit the report and code, push to `claude/hopeful-gates-wkm83i`.
