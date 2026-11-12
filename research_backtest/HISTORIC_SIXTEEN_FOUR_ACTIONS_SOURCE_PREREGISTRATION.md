# HISTORIC 16-CODE: PRE-FROZEN four dated action bridges and 13-gap review protocol

**2026-11-12; follow-up to immutable PR #71 (one 4725 loss-covering reduction).**
This is transparently **posthoc research-source QA**, not prespecified stock-return optimization, future-proof selection signal, normalizing a complete universe, or full-corporate-action adjustment.

## Frozen input and classification BEFORE running another descriptive source replay

- Pin original private/noncommercial GitHub price ZIP **5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952**, run **43205148964**, artifact **13937221202**, 16 code/exit-date historical episodes, 26,363 valid OHLCV rows, 2,232 red+2x T-close signal days.
- Pin immutable preregistered cohort ZIP **2dffe977edbf50e1fd172a70ba39f871d4dc5ac88cc6970f29fc73d3fdbe6b93**, run **43203857762**, artifact **13936187268**.
- Pin matched seven-pattern private ZIP **c47f792d3e7cb14be0296f9950eb32e3168304c0ccd6d8cc8d90294dd0290b24**, run **43213467368**, artifact **13942492513**, 3,371 event×pattern-group rows, of which groups overlap; 2,232 original unique signal events, 1,900 strict source QA, 290 gap10 ALL_EVENTS paired. Match controls are unadjusted and NOT causal/issuer verified.
- Every archive must pass ZIP SHA256, inner manifest/file hashes and original independent event/pair byte replay. Preserve historical 16-code denominator and original 2,232 signals including non-matched and right-censored rows.

### Fixed price-continuity screening threshold (POSTHOC manual review only)

For every code's consecutive **valid observed provider K bars**: flag (a) abs(next open / prior close - 1) >= **18%** regardless of calendar gap OR (b) calendar gap >= **8 days** AND abs(next open / prior close - 1) >= **8%**. This is a HIGH-RECALL REVIEW SCREEN, not proof of erroneous source, not a corporate action classifier and not a trading filter. Holiday closure, halts, real market movements and code reuse can all trigger it; the raw OHLCV / lookback is **unchanged**. Independently retain every code and previous/new session date with calendar-gap observations and raw price ratio. Never silently discard flagged events, fill calendar gaps, or deduce common-share membership from code format.

### Four documented historic corporate-action cases / fixed same-share value bridges

| Historical code | Effective ex/resume session | Observed prior session | Action | New shares held for each prior share | Cash dividend per prior share | Source quality |
|---|---|---|---|---|---|---|
| 3682 亞太電 | 2020-01-20 | 2020-01-08 | Loss-covering capital reduction; suspend Jan 9-17 | **0.65543142** | 0 | Reproduced 2019-12-18/19 issuer/exchange announcement; original MOPS not independently fetched |
| 4725 信昌化 | 2020-07-20 | 2020-07-08 | Loss-covering capital reduction; suspend Jul 9-17 | **0.4521275** | 0 | Reproduced May 18/Jun 18/Jul 15 issuer/exchange notice; original MOPS not independently fetched, PR #71 |
| 4803 VHQ-KY | 2020-11-03 | 2020-11-02 | Ex-right+ex-dividend: 500 free shares per 1,000 originals + TWD 0.6/share | **1.5** | **0.6** | Reproduced 2020-10-05 issuer statement; record date Nov 9, actual cash pay Nov 26; stock-bonus shares have separate delivery/listing, cannot assume T+H liquidation |
| 4947 昂寶-KY | 2016-08-19 | 2016-08-18 | Ex-right+ex-dividend, stock dividend TWD 2/share (=0.2 share) + TWD 6 cash/share | **1.2** | **6.0** | Historic Goodinfo / HiStock dividend schedules; **secondary schedule, NOT independently acquired 2016 issuer filing** |

Factual evidence (published sources/reproductions, **do not claim original signed source files collected**):
- 3682 2019-12-18/19 exchange notice https://news.cnyes.com/news/id/4424911 ; 2020-01-14 listed common shares https://news.cnyes.com/news/print/4433972 ; earlier official-company handbook references reduction https://www.aptg.com.tw/export/sites/aptg/others/download_pdf/IR/2022620Shareholder02.1.pdf (do not rely on handbook alone for exact ratio)
- 4725 previously frozen PR #71: https://news.cnyes.com/news/id/4494785 and https://news.cnyes.com/news/id/4506570
- 4803 2020-10-05 dated issuer notice https://tw.news.yahoo.com/%E5%85%AC%E5%91%8A-vhq-ky108%E5%B9%B4%E5%BA%A6%E7%9B%88%E9%A4%98%E5%88%86%E6%B4%BE%E9%99%A4%E6%AC%8A%E9%99%A4%E6%81%AF%E5%9F%BA%E6%BA%96%E6%97%A5%E5%8F%8A%E7%9B%B8%E9%97%9C%E4%BA%8B%E5%AE%9C-072152380.html ; independent schedule https://statementdog.com/analysis/4803/dividend-policy
- 4947 historic schedules https://goodinfo.tw/tw/StockDividendSchedule.asp?STOCK_ID=4947 ; https://histock.tw/stock/4947/%E9%99%A4%E6%AC%8A%E9%99%A4%E6%81%AF
- Official TWSE price-reference calculation for reduction and ex-rights (methodology, NOT evidence specific 2016/2020 issuer actions): https://www.twse.com.tw/zh/announcement/reduction/twtauu.html and https://www.twse.com.tw/zh/announcement/ex-right/twt49u.html . Source rights: **FinMind Free PRIVATE NONCOMMERCIAL ONLY**.

### One documented crossing position scenario, not universal adjustment

For an ORIGINAL T+1 open → T+H observed close holder:
1. Only if T+1 open session date is **strictly before** an action's effective trading date and T+H close is **on/after** that date, change final economic holding by \`new_shares_per_old_share * final_close + cash_dividend_receivable_per_old_share\`.
2. Otherwise return the exact original unadjusted gross price ratio. Apply the same rule to both event arms and comparison/control arms without using returns to choose them.
3. **Critical**: cash dividends are accrued shareholder receivables, not necessarily received/tradable by T+H. Stock dividends may not be delivered or saleable at T+H (4803 special), fractional-share cash-in-lieu varies, and order fills/halts/price limits are not verified. These are **economic-entitlement illustrative scenarios, NOT executable trade PnL**.
4. Dates, ratios, cash and 18%/8-day thresholds are fixed before recomputing any new matched statistics in this PR. Do NOT train/select a strategy on these corrections. All other actions on ANY code (including unlisted events on the four) remain UNKNOWN/unadjusted.
5. Preserve exact 2,232 event dates, seven pre-T features, all original nonspike controls and 0/5/10/20 cluster gap denominators.

**Important uncovered older incidents:** 6149 raw source large, long-gap jumps in 2007/2008 remain **UNRESOLVED**; do not infer any change in legal issuer or reduce stock share counts without dated documentary proof. Even known four cases do not establish complete historic issuer/venue/class registry, ordinary stock PIT eligibility, ability to fill market orders, full cash flows, or full 2006–2025 TWSE+TPEx universe. Next seek original 2007/08 exchange records and actual historic issuer master and complete corporate action sources with permitted licensing.
