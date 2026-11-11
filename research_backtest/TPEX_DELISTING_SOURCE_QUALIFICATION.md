# TPEx terminated OTC listing history — source qualification (NOT_VERIFIED)

Research-only evidence protocol, 2026-11-11. This is **not** an ingested dataset, successful endpoint probe, or a pass of the historical-universe quality gate.

## Candidate official source

- TPEx mainboard terminated-listing page: https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html
- Authority: Taipei Exchange (TPEx); separate from TWSE's already verified 265 terminated-listing records.
- Current status: **candidate URL identified from existing project documentation; response format, date coverage, security types, completeness and reuse rights NOT_VERIFIED**.
- Do not infer that all OTC issuers are covered, or that the page is a historical PIT snapshot. Do not invent an API endpoint from page URL patterns.

## Bounded next live qualification

1. Manually inspect the public official page and its network requests **without credentials**. Record the actual resolved HTTPS endpoint, redirect chain, page publication/collection time, and parameters; pin an explicit host+path allowlist before any automated request.
2. A single small retrieval only: maximum five attempts on 408/429/500/502/503/504/520–524 or transient network errors; no retry for 400/401/403/404 or certificate failures; 20-second timeout, capped response size and backoff. Fail closed on unknown schema or redirect. No all-year crawl.
3. Save **unaltered response bytes**, timestamp, request parameters, response status, SHA256 and a separately derived normalized table with its own hash. Preserve partial files on failure. No secrets or personal account access.
4. Validate source column names, code/name, first/last observed listing dates if supplied, termination date, termination reason, issuer/security type, transfer-to-TWSE flags and potential code reuse. Explicitly mark each absent field UNKNOWN, never synthesize it from other columns.
5. Test at least three real rows against separately retrieved official announcements, including a historical termination and any market transfer. Record contradictory evidence and numerator/denominator of validated rows.
6. Confirm legal terms for automated retrieval and storage before bulk retention or any external backup. Artifact 14-day retention is **not** durable storage.

## PIT and survivorship restrictions

- Termination data collected today is retrospective and cannot become a feature known at historical T. Use it only to audit missing dead securities, with independently established listing intervals and identifiers.
- A four-digit code is not an issuer identity; a market transfer, renamed company, security-type change, or code reuse creates distinct instrument intervals until verified.
- Historical TWSE and TPEx membership denominators must be reconstructed independently. A six-date OHLCV sample and the TWSE termination list are insufficient.
- Until official source schema, scope, retention permission, listing intervals and independent validation pass, keep historical-universe gate **NOT_VERIFIED** and do not enable real-stock/full-market backtests.

## Acceptance artifact for follow-up

A bounded research-only run should publish: source URL and retrieval timestamp, SHA256 of raw bytes and normalized rows, schema inventory, dated row samples, coverage/unknown-field counts, independent cross-checks, explicit license status and STOP_ERROR / STOP_REVIEW_REQUIRED gate decision. Do not alter production scanner, LINE, or Kronos.

## Bounded public-page inspection implementation (follow-up)

The isolated research workflow `.github/workflows/tw_volume_tpex_delisted_page.yml`
will automatically run once after its own merge to `main`, or on manual dispatch.
It performs **only one fixed query-page GET** to
`https://www.tpex.org.tw/zh-tw/mainboard/listed/delisted.html`.
The page is an official *search UI*, not a documented dataset API.

- Maximum five attempts with 20-second timeout, 6-MiB body cap,
  2/4/8/16-second exponential backoff and 0–0.5s jitter. Only retry
  transient network failures and HTTP 408/429/500/502/503/504/520–524.
  Do not retry authentication, parameter or TLS failures. Reject redirects
  to any changed URL.
- Save original official HTML response, retrieval time, SHA256 and a small
  machine-readable inventory of visible forms, script names, and HTML action
  hints. **Action hints are not approved API endpoints and are never fetched
  automatically.**
- The gate independently re-parses and hashes the response. On valid page
  evidence it yields `STOP_REVIEW_REQUIRED`, because no historical rows
  have yet been proven. If the host blocks cloud runners, the page changes
  or evidence cannot be verified, it returns `STOP_ERROR` and preserves
  the raw file/diagnostics when available.
- There is no all-year crawl, user login, proprietary dataset, production
  write, real-market performance claim, or automatic progression past
  historical identity/PIT/licensing gates.
- GitHub Actions artifacts are temporary (14 days) and must not be called
  independently verified permanent storage.

The next phase must examine the archived official page and identify the
actual query mechanism, along with any documented terms, before adding
an allowlisted source-data request. Avoid silently assuming OpenAPI
snapshots provide historical terminating-listing coverage.

## Page-linked JavaScript qualification: next bounded automatic step

Official query-page [run #43013935293](https://github.com/jaychung0517/Line-Bot/actions/runs/43013935293)
succeeded on the first request and preserved real TPEx HTML. The actual
page shows a `tables.init` call with `pattern: API_PATTERN`,
`action: "company/deListed"`, `autoLoad:true`, `serverPaging:true`,
and form inputs `code`, `date`, `reason`.

**A complete documented API URL has not yet been verified.** The page
references three official scripts, which the *new* bounded workflow now
retrieves from explicitly pinned official URLs:

- `https://www.tpex.org.tw/rsrc/asset/js/global.js`
- `https://www.tpex.org.tw/rsrc/js/main.js`
- `https://www.tpex.org.tw/rsrc/js/tables.js`

Only these three scripts are fetched, with strict HTTPS URL allowlist,
20-second timeout, 3-MiB maximum source size, 5 maximum attempts on
transient network/HTTP 408/429/500/502/503/504/520–524 errors,
exponential delays, 1.5-second gaps, original SHA256/bytes inventory,
and bounded route keyword excerpts. No JavaScript is executed and no
inferred data URL is contacted. The gate returns `STOP_REVIEW_REQUIRED`
after successful script source inspection, preserving original JS and
quality report as a 14-day GitHub artifact.

The *next* phase must derive the exact URL and query parameters from
these archived official scripts, then separately test a narrow query
and validate real historical codes, dates and categories. The action
token `company/deListed` alone is **not** sufficient to authorize a
market-wide historical crawl or prove complete delisting membership.

## Exact official POST API, verified from original live scripts

The successful official script artifact from [run #43014663196](https://github.com/jaychung0517/Line-Bot/actions/runs/43014663196)
documents the website's JavaScript implementation, not a guessed API:

- `main.js`: `API_PATTERN="/www/{LANG}/{ACTION}"`
- Terminated-listing HTML: `action:"company/deListed"`, language `zh-tw`,
  form fields `code`, `date`, `reason`, and `serverPaging:true` with
  `pagin:10`
- `tables.js`: `$.post(_.apiAction, oData, ..., 'json')`, adds
  `response=json`, `paging-offset=0`, `paging-size=10` to first page

Therefore, the **separately verified fixed URL to qualify** is:
`POST https://www.tpex.org.tw/www/zh-tw/company/deListed`

The next bounded probe sends the exact website-style initial form fields
`code=""`, `date=""`, `reason="-1"`,
`response="json"`, `paging-offset="0"`, `paging-size="10"`.
This is one *first-page* request, **not** a whole-universe fetch.
Any additional pages, years, types, or dates require their own authorization
and independent technical/legal coverage review. Original bytes and SHA256
are archived for 14 days, with fail-closed quality gates.

Even if ten TPEx rows are returned, this alone **does not prove** those
are ordinary shares, identify all historical delisted instruments, or
make termination information available before the announcement date.
The raw table must be independently reconciled with official notices,
listing-start dates, transfers, corporate actions and price histories
before historical return research can use the data.

## 2026-11-11 live first-page result and bounded year-filter extension

[Run #43015364282](https://github.com/jaychung0517/Line-Bot/actions/runs/43015364282)
successfully retrieved 7 **current-year (2026)** terminated-listing rows,
on the first official POST request. The response has one table and exactly
five fields: `股票代號`, `公司名稱`, `終止上櫃日期`,
`終止上櫃原因`, `公司資料網址`. Server `totalCount=7`
lives **inside the table**, not at JSON root; the previous first-page
manifest conservatively marked that outer-root total as unknown.

The original official page date selector is `data-format=YA` with a
2021-01-01 picker floor. Its archived JavaScript explicitly renders
option values `"ALL"` (all) or `"YYYY"` (specific year). The next
**two-query** experiment validates only `date=2025` and `date=ALL`,
with `paging-offset=0`, `paging-size=10`, keeping the original
official endpoint fixed and using separate SHA256-pinned response bytes.
It must never automatically iterate pages or years, and it does not
imply any coverage before the official UI's 2021 floor.

Even a reported table `totalCount` is **retrospective server metadata**,
not proof of listing-event completeness, ordinary-stock type, PIT-safe
trading knowledge or licensing rights. Continue to STOP_REVIEW_REQUIRED
unless independent evidence resolves these gates.

## 2026-11-11 verified official retrospective server count and depth sample

Two-query official [run #43016113218](https://github.com/jaychung0517/Line-Bot/actions/runs/43016113218)
returned **2025: 6 records, ALL: 10 first-page records and an official
table-level `totalCount=583`**, both on first attempts. It confirms
the site supports a retrospective all-year paginated view, but **only
the retrieved pages have been source-verified**.

A new separate, fixed-scope discovery step will retrieve the first
`ALL` page, read its bounded server `totalCount`, then sample
up to four additional offsets near 25%, 50%, 75% and the **final page**,
with at most 10 records per request. For the observed count 583, the
sampled offsets would be **0, 140, 290, 430, 580**, i.e. up to
43 source rows, never the complete 583. Total count must remain stable,
each requested page must match the source SHA256 and expected row count.
Transient network/HTTP 522 retries are bounded, with a 1.5-second
inter-request pause. Any mismatch stops with preserved partial artifacts.

This establishes sample historical *depth* only, not completeness of
TPEx terminated-listing membership or unbiased instrument identities.
No full 59-page archive, market-trading strategy, corporate-action
backfill, PIT assertion, or independent permanent backup is enabled.
