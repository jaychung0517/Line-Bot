# TW volume research — Phase 1

**Independent research prototype.** No import or change to `pattern_scanner_stage1_integrated.py` or `stock_scanner_integrated.yml`; no LINE push or orders.

## Scope

- FinMind `TaiwanStockPrice` per stock: **raw/unadjusted** OHLC, trading volume in shares, turnover in TWD. The public API is subject to rate and licensing limits.
- FinMind `TaiwanStockDividendResult` is used **only** for preliminary corporate-action proximity flags; it is **not** complete corporate-action adjustment.
- Confirmed after-close event: `close > open` and `volume_t >= 2 ×` any of `volume_(t-1)`, mean of `volume_(t-5:t-1)`, or mean of `volume_(t-60:t-1)`. No future bars in denominators.
- At least 500 *valid historic bars* before the event; no silent duplicate dates. L1/L2/L3/L4 liquidity flags only, not screening exclusions.
- First-stage candidate events are **not** adjusted pattern labels or verified returns. Do not interpret as actionable trading advice. Survivorship bias, delisting, corporate actions, and exchange-rule changes remain open.

## Run offline regression tests

```bash
python -m pip install pytest
python -m pytest -q tests/test_research_phase1.py
```

## Manual real-data smoke sample

```bash
python -m research_backtest.phase1 --tickers 2330,2317,2603 \
  --start 2020-01-01 --evaluate-from 2023-01-01 --end 2026-11-06 --min-history 500 --out research-output
```

On GitHub, the new workflow supports manual `workflow_dispatch` and uploads output as a 14-day temporary artifact. PRs run offline tests only. `FINMIND_API_TOKEN` is optional and must be stored as a GitHub Secret. Do not commit any token.

The 2020 start supplies >=500 historical warm-up bars; the research evaluation begins 2023-01-01. Without this warm-up, a 2023 download would only evaluate signals beginning in roughly 2025.

Outputs: `raw/<ticker>.csv`, `events.csv`, `manifest.json` including data-quality issues and file SHA256 hashes. `action_risk=clear_in_list` means *nothing was returned in the queried corporate-action data near that date*, not that all action types were excluded.

**Next gate**: verify historical listing/unlisting universe, corporate-event adjustment, provider license and coverage, then build immutable Parquet snapshots and the V1.2 pattern/stop-loss research engine. GitHub Actions does **not** inherit ChatGPT's Google Drive permissions; configure restricted upload authorization separately.
