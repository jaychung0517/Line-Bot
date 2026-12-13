# V1.3 — 2020–2022 247 zero-row codes: official current-issuer review (2026-11-21)

## Frozen facts before doing any new request

- Owner-private state ZIP source QA, already reviewed in #179: 2,176/2,176 source replies, 1,929 with usable OHLCV in 2020–2022, exactly **247** with zero raw price rows.
- Of 247 zero-row codes, **143** have later-period (2023–2026/11/13) priced rows and **104** have no prices in either window. Both groups need historical identity evidence; neither equals unperformed GETs.
- Repo source collection is separate: 2017–2019 stocks and 2016–2021/08 ordinary TAIEX PRICE source batches (currently at most **17 stock + 3 index** per eligible run, contingent on **>=100 shared GET headroom**). Do not disable/change source workflows, force triggering, or spend FinMind calls during identity QA.

## This bounded follow-up

The new **network-free** crosswalk joins the 247 rows from **two independently SHA-attested, owner-private state ZIPs** to **the two separately licensed, already archived 2026 current-company issuer CSV evidence directories**, as verified by the pre-existing gate in `research_backtest.dual_market_current_identity.load_snapshot`.

- Official TWSE present-day company CSV: [government dataset #18419](https://data.gov.tw/dataset/18419); issuer fields include company code, registration ID and historical-looking listing date.
- Official TPEx present-day company CSV: [government dataset #25036](https://data.gov.tw/dataset/25036); issuer fields include OTC listing date.
- The correct normalized issuer snapshot artifacts are the **post-00000000-sentinel** source versions: TWSE #43124449227, TPEx #43124449233. Reuse only their independently validated raw bytes and manifests; refuse silently regenerated snapshot versions.
- Result is an owner-private 247-code review CSV, count breakdown, input source SHA references and output SHA. Output is created once, no overwrites.

Example, with previously restored PRIVATE artifacts:

```sh
python -m research_backtest.v13_2020_22_official_current_identity_crosswalk \
  --2020-22-state /private/source/2020_22_state.zip \
  --2023-26-state /private/source/2023_26_state.zip \
  --twse /private/official/current_twse_original_artifact \
  --tpex /private/official/current_tpex_original_artifact \
  --out /private/qa/v13_20261121_current_identity
```

The input paths above are illustrative private restored artifact paths, **not** paths known to exist in GitHub Actions. Never commit private source ZIPs or the output CSV.

## Interpretation rules

| Current official source clue | Allowed wording | NOT established |
| --- | --- | --- |
| Current-market listed date after 2022 | Retrospective **post-2022 listing lead** | Never traded in 2020–22, no earlier code use, no transfer |
| Current-market listed date <= 2022 | **Historical source gap review lead** | Proof of actual eligible trades every date or failed provider |
| Current-market listed date after first later price | **Possible transfer/code reuse/source contradiction** | Bad price or bogus listing |
| Same code in two current venue snapshots | **Issuer identity/collision review** | One continuous issuer or simultaneous tradability |
| Missing from both current lists | **Historic termination/transfer/coverage review** | Not listed during 2020–22 |
| Missing listing date | **Missing issuer lifecycle evidence** | A valid PIT interval |

**All output rows remain** `historical_listing_interval_verified=false`, `historical_ordinary_share_pit_verified=false`; the report remains `STOP_REVIEW_REQUIRED`. No replay, alpha, 30萬元現金回測, official market-EMA acceptance or trading signal is enabled by present-day identity snapshots.

## Genuine historical verification still needed

1. For each unresolved code, obtain **dated, source-specific licensed** TWSE/TPEx historical company lists, listing/termination/transfer notices, instrument category, issuer registration identity and publication/availability time. The [official TWSE termination dataset #11543](https://data.gov.tw/dataset/11543) is an approved historical *termination lead*, not full intervals.
2. Build effective listing intervals and prove every 2020–2022 signal date belongs to the correct company/security/market; identify code reuse, TDR, ETF, warrant, nonordinary security, suspensions, transfer windows and delisting. Avoid using a 2026 roster as a 2020 membership denominator.
3. Only for **confirmed formerly listed and tradable but missing source OHLCV**, try a separately lawful alternate historical price source with bounded requests and independent original source+QA hash. Do not redo all 247 FinMind GETs.
4. Original stocks and ordinary TAIEX PRICE continuation remains autonomous only within existing quota/backup/CI controls. Review actual `Actions` results and SHA-pinned private Drive backups before reporting advances.
5. Keep original 73-feature/11-exit research isolated; compare **after-cost net return percentage**, with Taiwan-dollar P/L and yearly/cluster robustness as checks, no R rank, no full PIT claims and no unsupported long-term alpha.

Source/rights provenance: `research_backtest/TWSE_TPEX_CURRENT_IDENTITY_SOURCES.md` and `research_backtest/OPEN_DATA_RIGHTS_AND_IDENTITY_SOURCES.md`.

No changes to `pattern_scanner_stage1_integrated.py`, `stock_scanner_integrated.yml`, production LINE, Kronos, existing trading rules or historical ZIPs.
