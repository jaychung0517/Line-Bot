# Historical 16-code raw-price availability and frozen-event T+H quality audit

Registered 2026-11-12. This is a retrospective POSTHOC source-data audit. Nothing here is a trade signal, real backtest profit, investable issuer-day universe, or verified official-market trading calendar.

## Immutable private source
Use ONLY original 16-code FinMind Free PRIVATE NONCOMMERCIAL historical price GitHub Artifact #13937221202, run #43205148964, ZIP SHA256 5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952. Read it from private same-repository GitHub Actions Artifact, verify outer SHA and every original inner source, normalized K and frozen derived-event SHA and row count. NO new market HTTP requests or provider calls.

Original archived denominators: 16 retrospective delisted/exit stock-code episodes, 26,580 provider RAW stock/day rows, 26,363 VALID normalized price K, 2,232 frozen red-K >=2x volume event days after >=500 valid prior K (15 eligible episodes; 2533 lacks sufficient history), 217 RAW stock/day entries deliberately omitted from the valid-priced K:
- 154 reported volume=0, money=0, open/high/low/close all zero. A source zero-volume day is NOT proof of official halt or legal trading session.
- 63 reported volume>0 AND money>0, while open/high/low/close all ZERO. Stock codes: 8705 42 rows, 8053 19 rows, 5505 2 rows. Data cannot establish executable trades despite positive provider volume/money and no price. Venue/security class, source semantics, official status and fillability UNKNOWN; no share prices imputed.
- All 26,363 original valid provider priced rows must exactly align normalized valid-K date/open/high/low/close/share-volume, and all 2,232 frozen original event dates must still be present unchanged. No source correction by guessing.

Independent real official TPEx 6149 June/July 2008 single-stock 43-day quote evidence verified 12 zero-volume no-price days and excluded normalized source K, but applies ONLY to that issuer/date range. DO NOT extrapolate official source findings to all source-invalid raw rows or other issuers.

## Original frozen signal future-path exposure
For every archived original event T and horizon H=1,3,5,10 subsequent VALID STOCK K (NOT H official exchange open trading sessions), count raw source stock/day entries falling strictly between original event K and its Hth subsequent valid priced K. Separate source records with zero volume/no-price and positive reported volume/no-price. Keep original 2,232 event denominator; right-censor events with no Hth future price rather than assume fill or zero return. This is an EX-POST quality warning only, NOT a T-close predictive or tuned eligibility rule.

Frozen source interpretation checks (all values from preexisting immutable source, posthoc quality baselines, not trained strategy conditions):
H1: 2228 complete, 4 censored, 17 event paths with unpriced RAW rows (10 zero-volume, 7 positive-volume).
H3: 2220 complete, 12 censored, 32 affected (25 zero-volume, 11 positive-volume).
H5: 2217 complete, 15 censored, 49 affected (39 zero-volume, 17 positive-volume).
H10: 2206 complete, 26 censored, 73 affected (57 zero-volume, 30 positive-volume).
Zero/positive classification event counts OVERLAP, never add them. 8053 accounts for 41 of the 49 H5 affected event paths; official 8053 exact historic issuer/day security class and source volume interpretation NOT verified.

No forward source status or next-day volume is ex-ante available at T. Every historical source quality warning remains EXPOST. Never drop bad return paths to improve hindsight profits. Original 6149 zero-trade June/July 2008 episode does not affect original 6149 75 red/2x signals within H<=10; June20 example was never an original red/2x signal.

## Verification and scope
- New isolated offline research Python, synthetic tests, this source note, one independent research-only GitHub workflow.
- First GH job runs the COMPLETE research regression test suite, checks immutable source bytes and emits only 16-code aggregate and 64 code-by-horizon derived summary rows, exact derived SHA and STOP_REVIEW_REQUIRED gate; no original private provider raw prices re-exported.
- Second automatic dependent GH job begins as soon as first succeeds, checks the SAME immutable archive SHA, restores the just-derived private artifact, independently recomputes 16-code QA and verifies output bytes exactly. No recursive trigger, no ongoing polling introduced.
- Preserve derived output privately in the previously permitted owner-only Google Drive location if access remains valid. Prior source remains private and noncommercial.
- Formal pattern_scanner_stage1_integrated.py, stock_scanner_integrated.yml, LINE, Kronos, brokerage, secrets, existing hourly watcher and two-hour report are completely OUT OF SCOPE.

Hard unresolved requirements: full TWSE+TPEx historic 2006-2025 ordinary stock company/venue/day population, code reuse and issuer legal identity, dated official quote/no-execution/halts and exchange market session calendar for all codes, all price/cash/share actions and actual distribution delivery, feasible T+1 executions/fees/taxes and independent representative OOS after-cost returns. There is currently NO supported all-stock profitable pattern result.
