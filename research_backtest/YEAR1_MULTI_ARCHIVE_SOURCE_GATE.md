# P0 YEAR1: official TWSE+TPEx multi-archive source-day evidence

User's latest instruction (2026-11-13) is **collect full 2025-11-13–2026-11-13 historical TWSE + TPEx ordinary-share daily data, including delisted/transferred securities, before new trading or stock-pattern analysis.**

## Source-only deliverable

`research_backtest/p0_year1_source_archive_ledger.py` is an **offline** standard-library-only verifier that reads previously owned owner-private official source ZIPs. It **does not** call market HTTP endpoints, buy data, operate a broker, infer trading signals or modify production services.

- Admission checks full ZIP CRC, member-name safety, OGD-v1 dataset-specific source identity and license, raw original bytes SHA256, true source trade dates, unique securities per market/day, actual OHLCV values, source summary counts, and normalized partition source-to-derived SHA/date/market/PIT flags when present.
- Duplicate identical `(market, trade-date, raw-source-SHA)` across multiple ZIPs is counted once; archived duplicates remain in evidence. Conflicting raw revisions for a market/date are reported and excluded from accepted source-day counts until reconciled.
- Outputs: `year1_source_ledger.json`, `year1_market_month_coverage.csv`, `year1_verified_source_days.csv`, plus `output_manifest.json` with derivative SHA256.
- The monthly matrix has 26 market-month cells and deliberately sets the unknown official-session/ordinary-issuer-day denominator to `UNKNOWN`, with `STOP_REVIEW_REQUIRED`. **A full-market latest day is not one year of the ordinary-share PIT universe.**
- All tests are synthetic, offline, and cover deduplication, conflicting revisions, tampering, incorrect dataset IDs, old-day exclusion, output non-overwrite and ZIP path traversal.

Usage on private archived ZIPs (source ZIPs are not committed):

```bash
python -m research_backtest.p0_year1_source_archive_ledger \
 --archives /private/market_original_1.zip /private/market_original_2.zip \
 --out /private/year1_ledger_001
python -m pytest -q tests/test_research_p0_year1_source_archive_ledger.py
```

## Verified initial real-source result (two existing, independently restored private archives)

- Original [2026-11-12 TWSE + TPEx source](https://drive.google.com/file/d/1tLJuRg37spDsSBV3SNi4Xfk-039QvIy-/view), original ZIP SHA256 `8fda969640a181d02895e2274c15bc2a7747a60d53bac1be638a290c740b24bc`.
- Later [TWSE 2026-11-12 + TPEx 2026-11-13 source+partition](https://drive.google.com/file/d/1m1lxMf09_TeoQwgmwG23MJ8JeuQBM_2Z/view), original ZIP SHA256 `00e6a5ef3aa29486f06861aed6f111882737e588d33055b637ae8b984c83dbe5`.
- Real offline admission: TWSE 2026-11-12 1,389 rows/1,378 priced; TPEx 2026-11-12 1,020/992; TPEx 2026-11-13 1,020/997. The TWSE source-day SHA is identical in both archives, so **three unique venue-days**, **3,429 total all-security observations**, **3,367 priced** and **62 unpriced** after dedup. No conflict. **No historical 2025-months acquired**. No specific ordinary-share PIT security typing yet.
- [Private output report and source-only verification scripts](https://drive.google.com/file/d/1qZDMyX1Se7yxdBysitWqmEasL8Ke29MO/view): output ZIP 13,713 bytes, SHA256 `63b224531f5901578d1f37378dc3cdd4a51b6d01d5cbb52ab8dfae555df9fc13`, original Drive ZIP independently redownloaded and byte-verified.

## Next genuine source acquisition dependency

Actual one-year **historical** all-market day-quote rights, complete official session calendar, complete issuer-day PIT ordinary-share classifications including delisted, 500 valid lookback bars (~2023 onwards), and historical corporate actions all remain NOT_VERIFIED. The official OGD-v1 permission for current-day TWSE #11549 and TPEx #11370 **does not automatically license** TWSE historic MI_INDEX or TPEx historic dailyQuotes automatic mass queries or indefinite retention. Ask providers for precise permission / formal archive delivery terms and exact total price; do not buy or automatically download restricted historic pages without authorization. Existing TWSE E-Shop contact: dataeshop@twse.com.tw; TPEx E-Shop: tpexinfo@tpex.org.tw. Both addresses were checked against official shops (email drafts created but **not sent**). Keep hourly monitor and two-hour reporter schedule unchanged, and protect formal scanner, LINE, Kronos, credentials and trading.
