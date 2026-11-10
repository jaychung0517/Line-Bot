# Phase 5: dated whole-market official table reconnaissance

This is a **bounded** experiment (six market-days, no historical mass crawl).
Its goal is to discover whether official dated entire-market tables can replace
slow single-stock-month retrieval for an eventual large backtest.

Endpoints:

- TWSE daily MI_INDEX: https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX
  with response=json, date=YYYYMMDD and type=ALLBUT0999.
  TWSE's public daily closing report page notes historical access begins
  2004-02-11, but field semantics and all-calendar coverage are unverified.
- TPEx dailyQuotes: https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes
  with response=json and date=YYYY/MM/DD.
  Historic date availability and field-name eras must be measured.

Research dates: 2010-01-04, 2016-01-04, 2025-01-02 in both markets.
Reference *code presence checks only*: TWSE 2330, TPEx 8069/6488.
Raw responses, SHA256, lookup timestamps and schema summaries are archived.

The parser selects a unique price table by **column labels** instead of a
hard-coded table index; a missing or ambiguous table is flagged, not coerced.
A four-digit numeric code is merely a heuristic presence check, not proof the
row is an ordinary stock or that a reused identifier refers to the same
historical instrument. This phase does not calculate returns or portfolio PnL.

No OAuth, paid FinMind, brokerage API, LINE, trading or production scanner.
One run auto-triggers when this isolated workflow merges to main, and retains
an artifact for 14 days even when it stops. The quality gate prevents
unverified securities, corporate actions, PIT and calendar data from being
treated as validated trading signals. This discovery phase is not a permanent
backfill or external resumable database.

Potential scale: one market-day request can cover far more symbols than
thousands of per-symbol monthly requests, but the design must first verify
rate-limits, historical extent, security types, daily volumes/turnover, and
licensing. No unattended multi-year download is enabled.

Manual review is needed before enabling full-scale real-market backtest,
especially for historical delistings and changing instrument identity.
