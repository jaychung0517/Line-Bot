# Licensed TPEx #11394 application history: exact single file source gate

Dataset-specific government portal: https://data.gov.tw/dataset/11394
Portal-listed exact CSV resource:
https://www.tpex.org.tw/web/regular_emerging/apply_schedule/applicant/applicant_companies_download_UTF-8.php?l=zh-tw&y=ALL

The government portal explicitly states dataset #11394 **申請上櫃公司**
provides companies that **ever submitted** OTC listing applications, and
uses Open Government Data License version 1.0 for this linked resource.

**Application is not a successful listing.** This CSV may include withdrawals,
re-applications, blank OTC trading dates, outdated company names and more
than one application for one stock code. Only original fields 申請日期,
股票代號, 公司名稱, 股票上櫃買賣日期, 備註 are inventoried.
Even a non-empty OTC trading date is a retrospective source claim, not
proof of a successful fill or PIT publication.

The acquisition performs at most ONE fixed official portal-linked HTTPS URL,
with 20-second timeout, 8 MiB max, and at most 5 bounded transient retries.
It rejects all redirects. HTTP 403/404 is STOP_ERROR on the first response;
do not alter user agents, cycle IPs, guess alternative query parameters,
crawl the TPEx /www/zh-tw/company/deListed restricted website or
bypass an access-control response.

On 200/schema success, archive source bytes + SHA256 + UTC retrieval
timestamp, normalized application events, null dates, year coverage,
duplicate application-code event counts and official notes. Separate
source-specific independent gate replays originals and verifies exact
normalized rows. A valid source intentionally exits STOP_REVIEW_REQUIRED
(3) because source cannot establish an all-market historical issuer-day
membership ledger. Source block or schema change exits STOP_ERROR (2).

No real price OHLCV backfill, no stock-type or trading-session proof, no
orders, no production scanner, LINE, Kronos or PnL estimates. No
inference from missing applications to zero/invalid listings.
