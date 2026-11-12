# TWSE recently listed companies — government open-data ID 11542

Government portal: https://data.gov.tw/dataset/11542
Exact portal-linked government-open-licensed single CSV resource:
https://www.twse.com.tw/company/newlisting?response=open_data

This **recent** company listing source publishes company code/short name,
application dates and a source-reported stock listing/trading start date.
License is OGD Taiwan version 1 **only for this published resource**.
The source's first and last actual dates, number of entries, date formats,
blank dates and issuer coverage are UNKNOWN until the GitHub live artifact
is inspected. No 2006–2025 full census assumption is permitted.

Research-only one fixed HTTPS GET (20s timeout, 8MiB cap, max 5 bounded
transient retries, reject redirects); preserve immutable original bytes,
retrieved-at timestamp, SHA256, year/date coverage and normalized dates.
An application date is NEVER promoted to a listing/trade date; an empty
first trading date remains UNKNOWN. Retrospective listing dates are not
the source's *then-known* publication-time or evidence of a first fill.
Code string alone does not resolve code reuse, market transfers,
corporate actions, trading suspensions, security classes or issuer IDs.
This does not supply TPEx data, delisted stocks or backtestable daily prices.

Independent source replay yields intentional STOP_REVIEW_REQUIRED exit3
for correctly observed limited data; STOP_ERROR exit2 on unavailable,
blocked, malformed or tampered source. No production scanner, LINE,
brokerage, Kronos, full-market backfill or trading allowed.
