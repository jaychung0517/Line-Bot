# Historical quality gate — V1.2 preserved

Run `python -m research_backtest.history_quality --out <new-directory>`.
The directory must not exist: reruns preserve earlier observations. Requests are
bounded (maximum 14), public, without OAuth or LINE access. Raw response bytes,
request parameters, retrieval timestamps, SHA256 and schema summaries are saved.
No schedules, production imports, order placement or pattern/trade execution.

The probe samples 2006/2016/2025 January for 2330 and 6488, plus two non-zero-leading
four-digit delisting inventory candidates. The latter remain **unclassified** until
official security type and stable instrument identity have been established. The
inventory date is never interpreted as listing date or historical knowledge time.
Calendar comparisons are against the same provider and do not establish accuracy.
Missing dates are unclassified, never filled with zero-volume bars.

## Required acceptance before scaling

- Official TWSE and TPEX historical listing, delisting, market transfers, code
  reuse and instrument identifiers, with evidence dates and ordinary-stock type.
- Market-specific official sessions including Saturday makeup days, typhoon
  closures and instrument suspension intervals. Separate missing from not listed.
- Cash dividends, stock dividends, reductions, splits and suspensions verified
  against official announcements; effective/announcement/payment dates distinct.
- Compare a stratified sample with an independent source. Quantify matched
  instrument-days over an official denominator by market, year and delisting status.
- Provider revision policy, licensing/retention permission and historical known_at
  evidence. Snapshots fetched today cannot by themselves establish historical PIT.
- Repeat retrieval and classify revisions; replay frozen bytes and verify hashes.

Until these pass all gates remain NOT_VERIFIED. Baseline helpers are tested on
fixtures only; no pattern labels or return claims are produced. Keep T−1 features,
T close confirmation, earliest T+1 execution; long only, <=5 positions, <=20% each,
LINE one stock per line. Full V1.2 remains the existing Drive specification.

## Automated execution and safe stopping point

The isolated `tw_volume_history_quality.yml` workflow is triggered by the
**one-time merge that modifies its own workflow file on `main`**. It also
supports manual `workflow_dispatch`. There is **no recurring cron**, no
automatic all-market backtest, and no Google Drive OAuth/Secret access.

Starting with the 2026-11-10 official-source update, this workflow runs
the research regression suite then queries **six allowlisted TWSE/TPEx public
datasets** with bounded retry. The prior FinMind-only `history_quality.py`
remains available for read-only reproducibility, but it is no longer the
default source in this workflow. Raw response SHA256 values, source identity,
HTTP/network attempt counts, `quality_report.json`, and
`quality_gate_result.json` are archived for 14 days even when the
gate rejects progression. See `OFFICIAL_SOURCES.md` for exact endpoints,
retry policy and coverage limitations.

**Stop policy (no implicit approval):**

- `STOP_ERROR` (exit 2) for missing report, failed provider request,
  unrecognized schemas, unsafe/missing raw bytes, or hash mismatches.
- `STOP_REVIEW_REQUIRED` (exit 3) for any missing official historical
  membership/calendar/corporate-action/PIT/usage-license/independent-provider
  evidence or independent approval. This **is expected with current data**.
- Only a separately reviewed, explicitly verified quality gate can permit
  any eventual real-market pattern/return backtest. The historical-quality
  workflow itself never triggers trading, LINE pushes, or later workflows.

A failed GitHub Actions result at the review gate intentionally means
**the automation stopped safely**, not that invalid data was accepted.
No Windows PC or new Google OAuth authorization is required to execute the
public data quality probe. Important artifacts should be preserved before
their 14-day retention period expires; there is no automatic Drive upload
in this workflow.

## FinMind restricted trading-suspension endpoint (2026-11-10 follow-up)

A previous automated quality run (GitHub Actions #42831725502) received HTTP
400 for `TaiwanStockSuspended` with a public request including `data_id=2603`.
The upstream documentation lists the dataset as **Backer/Sponsor-only** and
documents a **market-wide date query** (without a required `data_id`). The HTTP
400 alone does **not** distinguish access restrictions from invalid parameters.

Official provider documentation:
https://finmind.github.io/tutor/TaiwanMarket/Technical/

For a public, unauthenticated research probe, the code must **not query**
this paid dataset. It emits an explicit `not_requested_paid_tier` record,
`required_tier=Backer/Sponsor`, a documentation link, and **no invented raw
response**, observation count, or hash. This is *not* a claim of no trading
suspensions. The quality gate requires independent suspension/official
announcement evidence and returns `STOP_REVIEW_REQUIRED` (exit 3) when other
public requests are valid. Unexpected errors elsewhere still return
`STOP_ERROR` (exit 2).

No paid subscription, access token, OAuth scope, or production workflow is
changed. Official TWSE/TPEX/MOPS sources may be investigated in a separate
evidence-gathering step; they must be independently validated for historical
coverage and point-in-time publication before use in any real-market backtest.
