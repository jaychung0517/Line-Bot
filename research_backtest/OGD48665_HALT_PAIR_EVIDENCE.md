# OGD #48665 — 2026 halt/resume candidate pairs (artifact replay only)

This audit uses **two previously downloaded and individually licensed government open-data sources**; it contacts **no market-data host** and performs no trading, backtesting, or website crawling.

| Source | Pinned previous GitHub run | Read-only content |
|---|---|---|
| [TPEx government OGD #48665](https://data.gov.tw/dataset/48665) | [43133388999](https://github.com/jaychung0517/Line-Bot/actions/runs/43133388999) | 362 source rows of observed **2026-only** halt/resume records; original + normalized CSV SHA256 and parser QA |
| [TPEx government OGD #25036](https://data.gov.tw/dataset/25036) | [43124449233](https://github.com/jaychung0517/Line-Bot/actions/runs/43124449233) | 897 current-company snapshot rows, **not** historical PIT membership |

The two source artifacts have **14-day** retention and are not permanent backups. A missing or expired artifact must fail closed; no automatic fresh web request or hidden substitution is permitted.

## What has been observed

Independent inspection of the corrected source archive #13905629192 finds:

- 362 official records labelled ROC YEAR 115 (2026), divided into 181 halt-only and 181 resume-only rows.
- Exactly 181 distinct source code strings. Each source code appears once with a halt day and once with a resume day. All 181 dates are chronologically ordered, with no observed halt ending before it begins.
- Calendar-day differences across 181 candidate pairs: **115 pairs one day apart, 65 pairs three days apart, 1 pair four days apart**. These are calendar differences only, **not a trading-session-duration count**.
- Only **15 distinct four-digit numeric code strings** occur (30 source records). Of the 15 code strings, **12** match a present-day OGD #25036 listed OTC company code and **3** do not. Presence now does **not** establish common-stock type or listed/tradable status at the historical event date; absence now does **not** prove historic delisting.
- Remaining **166 code strings** include 5/6-digit and alphanumeric instruments, and are **not** validated as ordinary common stocks.

These findings remain observations and cross-source candidate matches, not verified official suspension intervals at every stock-day.

## Fail-closed output

The independent `research_backtest/ogd48665_halt_pairs.py` program:

1. Loads two pinned GitHub run Artifacts and replays each source's existing independent QA (original CSV bytes, normalized CSV, SHA256, missingness, dataset-specific license and PIT flags).
2. Groups by source record year + security code. Only a single unambiguous halt-only and resume-only pair with chronological exact dates becomes a **candidate interval**. Duplicates, missing legs, invalid chronology and year mismatch become **quarantined unresolved groups**, never invented no-trade rows.
3. Labels four-digit **format candidates** and present-day TPEx code-string matches separately, without claiming stock issuer identity, stock type or as-of tradability.
4. Saves a minimal candidate CSV and source-manifest hashes, with `ordinary_share_verified=False`, `market_session_block_verified=False` and `point_in_time_verified=False`. No confidential credentials or unrelated company details are included.
5. A second module independently replays source files and output to check integrity. Any tampering or unsupported PIT/stock/tradability claim produces `STOP_ERROR`; valid candidate data deliberately produces `STOP_REVIEW_REQUIRED` (exit 3).

The research-only `.github/workflows/tw_volume_ogd48665_halt_pair_audit.yml` auto-runs once when merged and pulls only those two already existing archives using GitHub Actions `actions: read` permissions.

## Required evidence before real-market backtesting

This dataset has neither a verified publication-day timestamp nor multi-year coverage. Even observed halt/resume dates cannot be assumed to imply exact fill/no-fill behavior without a qualified exchange calendar, instrument class and independent dated announcement. These 2026 pairs must **never** enter a model feature as if available on an earlier T-1/T-day observation.

Next critical steps: qualify specifically licensed **multi-year** historic suspension data, independent security lifecycle/transfer records and corporate actions; verify 2006–2026 TWSE+TPEx daily market-wide OHLCV denominator, market sessions, data rights and permanent independently restorable backup. Do not expand into a full-market return study while external quality gates remain NOT_VERIFIED.

Production `pattern_scanner_stage1_integrated.py`, `.github/workflows/stock_scanner_integrated.yml`, LINE, Kronos, trading credentials and restricted TPEx delisting website are untouched.
