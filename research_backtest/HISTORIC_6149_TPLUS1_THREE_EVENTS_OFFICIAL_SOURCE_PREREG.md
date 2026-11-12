# Frozen plan: three original 6149 signals, their T and T+1 official trading-state source

2026-11-12, after historical status source runs #43224742439 and #43225855498, and BEFORE new official queries. This is posthoc research-quality validation and not ex-ante feature optimization.

## Source lineage / original denominators
- Frozen retrospective 16-code cohort artifact #13936187268 ZIP SHA256 2dffe977edbf50e1fd172a70ba39f871d4dc5ac88cc6970f29fc73d3fdbe6b93.
- Frozen FinMind Free PRIVATE NONCOMMERCIAL original 16-code provider price ZIP #13937221202 SHA256 5878ae1cc2b312418fc3efa5742b3bbc4182bb64249e9086047f08df5e576952. 26,363 valid observed stock bars, 2,232 original red/2x T-close signals, 75 original 6149 signals.
- Prior actual official TPEx one-issuer source zip #13948225663 SHA256 5b54edfb728f4f8e8fa71e68d9519e64667848103e5e2aa3693b08afaee2d6cd. Original TPEx HTML contains real afterTrading/chtm status action; original 6149 2008/06 quote month already archived, and must not be requested again.

Exactly THREE (all) original 6149 red/2x source signals AFTER TPEx status archive starts (2008-04-09):
- T=2008-04-25, first source observed T+1=2008-04-28, original T+1 600,319 shares, event T close 12.00, T+1 open 12.10.
- T=2008-05-12, first observed T+1=2008-05-13, T+1 550,769 shares, event T close 11.20, T+1 open 11.95.
- T=2008-06-05, first observed T+1=2008-06-06, T+1 11,000 shares, event T close 10.05, T+1 open 10.05.

These exact dates were frozen in PR #69 original source, not cherry picked based on profitability.

## Only eight new public TPEx requests
- Six exact dates 2008-04-25/28; 2008-05-12/13; 2008-06-05/06, on previously proven official historical trading-state endpoint afterTrading/chtm. The official fields are securities code/name, changed trade, periodic trade, minutes per auction, and stop-trading flags. A 6149 status record confirms category only for THAT day; absence means UNKNOWN, not normal tradability.
- Two single-stock 6149 quote months 2008/04/01 and 2008/05/01 via previously verified official source afterTrading/tradingStock. June 2008 TPEx original monthly quote response must be REUSED from private archival ZIP. TPEx volumes are thousands of shares, FinMind private source in shares, so round-offs are expected. Quoted OHLCV never guarantees a price-level fill.
- Only official www.tpex.org.tw HTTPS, maximum 8 fixed GETs, maximum 1.5MB per body, pause 1.3 seconds, timeouts, terminate on 403/429; no token/private secrets, alternate domains, CAPTCHA bypass, other stocks, full-market bulk or new FinMind provider queries. Archive original body bytes, URLs/status/SHA256, per-issuer matching fields, double replay.
- T-day status is a contemporaneous dated data snapshot, but historical publication time still unverified (do NOT assert original prespecified T-close feature). T+1 status is strictly ex-post observability, NEVER predictive input known on T. Absent status code, source errors, table mismatch, holiday, zero trading volume or missing quote cannot prove normal trade or suspension. 6149 Sep-2008 official 30-minute periodic and STOPPED evidence CANNOT be retroactively applied to these Apr/May/June signals.
- No original 2,232 signals, feature labels, controls or price source will be modified. This remains exploratory 16 exit-code histories, NOT 2006–25 full TWSE/TPEx PIT ordinary issuer-day universe, share action adjustment or investable after-cost OOS trade PnL.
- Formal original 2008 SEP stop notice and exact effective suspension day are still not verified and should not be guessed from missing quotes.

Production scanner pattern_scanner_stage1_integrated.py, stock_scanner_integrated.yml, LINE, Kronos, credentials and both recurring monitoring/report automations remain unchanged.
