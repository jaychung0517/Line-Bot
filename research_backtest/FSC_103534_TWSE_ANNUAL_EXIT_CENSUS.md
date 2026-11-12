# FSC #103534: TWSE listed-company annual listing/exit aggregates

Portal: https://data.gov.tw/dataset/103534
Exact linked source: https://stat.fsc.gov.tw/api/v1/public/datasets/103534/export

The regulator specifically lists its Government Open Data License version 1.
This is DIFFERENT from the previously tested FSC #103536 OTC monthly export,
which only carried two observed months. The new file advertises annual
fields 年度, 初次上市_家數 and 終止上市_家數. Its actual historical
year span must be read and verified from the original source; DO NOT infer
history from its title, publishing date or licensing.

A dedicated research-only GitHub Action requests just this one pinned URL
with bounded retry, 20s timeout and 8MiB cap. It saves byte-identical source,
retrieval time and SHA256, normalized annual counts, missing 2006-2025 years,
unknown count fields, and independent source replay. Blank is UNKNOWN, never
zero. The source run deliberately returns STOP_REVIEW_REQUIRED on valid data
because aggregate counts cannot identify securities or restore PIT market
membership. A schema/HTTP integrity fault returns STOP_ERROR with raw
evidence, and does not launch a full-market backtest.

Only 14-day GitHub Artifact retention; durable permitted restore NOT verified.
No data from restricted TPEx terminated company API, no full-market crawl,
no production scanner/LINE/Kronos changes, no credentials and no trading.
