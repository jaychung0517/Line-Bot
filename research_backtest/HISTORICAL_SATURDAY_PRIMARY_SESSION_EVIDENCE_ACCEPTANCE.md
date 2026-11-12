# Historical Saturday session evidence admission protocol (research-only)

Status: **NOT_VERIFIED**. Prepared 2026-11-13 Asia/Taipei. This document is an acceptance protocol, **not evidence** that a historical session occurred. No market downloads, simulated fills or retrospective PnL are authorized by this document.

## Trigger and provenance

PR #91 (main `045d46ad6f1177fc7cd3af9e6503c44f9601ccc7`) reported 140 private provider stock-date observations on 23 distinct Saturdays in 2006–2018 missing from the pinned Apache `exchange_calendars==4.13.1` XTAI candidate OPEN set. These are **disagreements**, not 23 proven venue sessions. Preserve original private ZIP SHA and original derived comparison SHA from Issue #9. Neither a provider price row nor a community calendar is a primary exchange notice. Do not publish underlying licensed private stock prices.

## Minimal primary evidence required for each disputed date

1. **Exact date and venue:** ISO calendar date, venue TWSE or TPEx **separately**, and security/board coverage. Never transfer a TWSE announcement to TPEx.
2. **Authoritative contemporaneous source:** original exchange or regulator dated announcement, official archival bulletin, or separately licensed government primary dataset; preserve exact source URL, publisher, retrieval UTC timestamp, publication/effective timestamp, source-version and immutable original byte SHA256. Third-party quotations are only discovery leads.
3. **Legal provenance:** record exact per-resource license/permission, redistribution/retention restrictions and attribution. Site-wide access is not presumed from a different OGD license. If permission is unclear, stop before automated bulk retrieval.
4. **Semantics:** distinguish actual continuous/periodic trading OPEN, clearing/settlement-only, makeup workday without securities trading, extraordinary closure (typhoon), announced-but-cancelled sessions, and post-event corrections. Historical official **effective** status must be corroborated; announcement alone may not prove actual trades.
5. **Bitemporal PIT:** store `published_at`, `observed_at`, `effective_date`, `superseded_at` independently. A retrospective correction may update ex-post truth but must not enter a T-time predictor before its publication.
6. **Independent confirmation:** compare a second independent authoritative source or independently archived exchange daily session-level data, recording any disagreement rather than voting it away. Stock K presence is a consistency check, not sufficient independent venue evidence.

## Fail-closed machine-readable adjudication contract

For each `(venue, date)`, produce `status` in `VERIFIED_OPEN | VERIFIED_CLOSED | CONFLICT | NOT_VERIFIED`; `source_1_sha256`, `source_2_sha256`, `license_scope`, `publication_time_quality`, `security_scope`, `reviewer_or_rule_version`, `reason`. Default status is `NOT_VERIFIED`; no guessed weekends, no community-calendar-only promotion. Conflicting official sources -> `CONFLICT` and quarantine; ambiguous venue scope or missing primary bytes -> `NOT_VERIFIED`. Verified session is eligible for *ex-post horizon alignment* only if source coverage is complete for **every intervening date** and exact venue, not for T-time features unless publication time independently proves availability. A source listing holidays only cannot establish unlisted weekdays OPEN.

## Required tests before any future promotion

- Saturday provider row + XTAI CLOSED but no primary bulletin => NOT_VERIFIED.
- Government notice says makeup office day only => NOT_VERIFIED for trading; do not mark OPEN.
- TWSE official OPEN but TPEx unverified => TWSE only; TPEx NOT_VERIFIED.
- Official cancellation after preliminary notice => preserve both versions and effective/ex-post status; prohibit future knowledge in T-time signal.
- Typhoon extraordinary CLOSED with weekday candidate OPEN => VERIFIED_CLOSED only on licensed official primary corroboration.
- Two official sources disagree => CONFLICT, no T+1/3/5 count.
- Missing date between T and T+H => block horizon; do not skip or impute.
- Partial 23-date confirmation => report numerator and exact confirmed date/venue list; remaining remain NOT_VERIFIED, never extrapolate to all 4,900 candidate sessions.

## Next executable research task

Seek **one** independently licensed official historical bulletin for the documented 2006-10-14 candidate makeup Saturday, check source publication date, actual TWSE/TPEx venue trading semantics, source rights, archive SHA and independent venue-day cross-check. Do not use third-party reproduction as final primary evidence. Once one date passes this gate, implement a source-only parser and offline tests under `research_backtest/` and `tests/test_research_*.py`; do not broaden to 23 dates without bounded rights, checkpoints and durable restore. No changes to production scanner, LINE or Kronos. Six external research quality gates and all-market OOS profitability remain NOT_VERIFIED.
