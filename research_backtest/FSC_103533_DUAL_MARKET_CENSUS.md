# FSC open data 103533: dual-market monthly company census

The Government Open Data Portal lists FSC source 103533 as a specifically
licensed Government OGD 1.0 data resource for both TWSE and TPEx public
company counts, by reporting month. The exact FSC export URL is fixed in
the research module. The runtime response, not metadata or title, establishes
the actual reporting coverage.

A single bounded GET, maximum five transient retries, 20-second timeout
and 8-MiB source cap preserve original CSV, SHA256, normalized counts,
unknown/missing month flags and independently reproduced quality gate.
No broad market crawl, private provider, accounts, brokerage, LINE or Kronos.

A null count is UNKNOWN, not zero. Monthly listed-company aggregates do
not provide issuer identities, delisted securities, actual historical
membership intervals, PIT timestamps or daily OHLCV. Even a 20-year
series of company counts could only act as a denominator sanity check,
not as the full research universe. Successful source retrieval must stop
with STOP_REVIEW_REQUIRED exit 3; invalid inputs stop with STOP_ERROR exit 2.

Compare independently against already preserved TWSE 2015-2025 annual
exit counts and official current snapshots only after definitions and
coverage are matched. Source-specific license does not apply to restricted
TPEx terminated-company website APIs.
