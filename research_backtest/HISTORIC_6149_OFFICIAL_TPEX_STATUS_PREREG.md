# Bounded 6149 TPEx official historical evidence audit — freeze before live requests

Date: 2026-11-12 (Asia/Taipei). Existing source-only 16-code study proved 6149 has 75 red/2x T-close signals and 1,060 valid observed stock price bars through 2008-09-10, with source intervals 115/20/17/11 calendar days. The 2008-09-02 newspaper reports prior **預收款券** status and a *proposed*, regulator-dependent halt; it does not give an effective halt start date.

This investigation is **NOT** a strategy or PnL study, a claim of actual market session eligibility, evidence of all-time fixed issuer identity, or authorization to repair 2007/2008 price gaps.

## Source and request limits frozen before live run

1. Public official TPEx page https://www.tpex.org.tw/zh-tw/mainboard/trading/info/altered.html confirms its historical altered/suspended trading lookup begins 2008-04-09. Request page once. Extract the *actual configured table action* from source-page inline Javascript. Only if there is exactly one strictly whitelisted relative action with an expected status-related name, run fixed-date status requests.
2. Official TPEx single-security history action afterTrading/tradingStock on the same host, documented in an independently reproduced official-website endpoint audit at https://github.com/TaiwanCCyoyo/stock-data-downloader/blob/main/docs/tpex-history-sources.md . It is a website endpoint, **NOT** latest snapshot OpenAPI; historical coverage must be validated. Only stock code 6149, Gregorian month samples 2007/10, 2007/11, 2008/06, 2008/07, 2008/08, 2008/09 (six requests). No other symbols, no whole-market bulk.
3. Only when the actual status action is discovered on the official page, at most six Gregorian status dates: 2008-09-08, 09, 10, 11, 12, 15. Maximum 13 GETs incl the page, HTTPS www.tpex.org.tw only, 1.5 MB per response, 1.5 second pause. On official 403 or 429, stop **all** future requests. Never try cookies, CAPTCHAs, alternate domains, paid endpoints or authorization bypass.
4. Preserve original body, URL, HTTP status, SHA256 and bytes, plus per-table summaries for each allowed request in a PRIVATE GitHub artifact and owner-only Drive backup. Independent original byte and parsed-summary replay. A 200/empty response means NO_6149_ROW_UNCONFIRMED, **NOT** normal-trading-day proof, halted stock, delisting or inactive issuer. Changing page action, ambiguous fields, unsupported schemas or 403/429 must remain review-required. Rows with literal code 6149 show only source table inclusion; precise suspension start needs dated authoritative notice and issuer/day semantics.
5. Even if 2008-09-11 official quotes appear (or don't), do **not** backdate prepayment status to 2007 or infer capital reduction from 80% quote jump. Code 6149's printed issuer name changed in other sources. Confirm legal entity IDs and board/venue changes before ordinary-share point-in-time classification.

Other source context:
- TPEx official altered-status lookup https://www.tpex.org.tw/zh-tw/mainboard/trading/info/altered.html
- TPEx official delisted company historical quotes FAQ https://www.tpex.org.tw/en-us/about/company/faq.html
- 2008-09-02 contemporaneous article https://ec.ltn.com.tw/article/paper/239696
- TPEx dated market notices index https://www.tpex.org.tw/zh-tw/announce/market/announce.html
- TPEx licensing, price web UI and paid bulk data rights cannot be conflated. FinMind Free provider prior archive is PRIVATE NONCOMMERCIAL; original TPEx case responses are also retained private.

Fail-close research state: all actual 6149 suspension start, historical issuer-day PIT class/venue/status, any 2007/08 corporate action, observed bar market fillability and 2006–2025 all-market adjusted real PnL are NOT VERIFIED. Production pattern_scanner_stage1_integrated.py, stock_scanner_integrated.yml, LINE, Kronos, credentials and existing scheduled monitor/report tasks are outside scope.
