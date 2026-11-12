# Historical issuer, corporate-event and durable retention acceptance gate (research-only)

Status: **NOT_VERIFIED**. This is a decision protocol, not permission to download data or evidence that any external quality gate has passed. Scope: 2006–2026 TWSE/TPEx ordinary shares, including delisted, transferred, suspended and reused-code histories. Keep the six external quality gates NOT_VERIFIED until individually evidenced.

## Immutable source admission record (one record per exact dataset/resource)

Record: dataset identifier, publisher, resource URL, exact version and retrieval UTC, SHA256 raw bytes, content type, observed coverage start/end, row counts by market/year/security type, observed missingness, and immutable artifact manifest. Record the exact published license URL, quoted clause identifier, observed license timestamp, whether automated acquisition is explicitly permitted, redistribution and retention conditions, and any access restrictions. **Unknown is not permission**. Never generalize one open-data dataset's license to a different endpoint. For TPEx `/www/zh-tw/company/deListed`, do not resume bulk crawling without explicit independent authorization; five-page technical probes are not an authorization.

## PIT issuer/event identity acceptance

Require issuer stable identifier and documented source semantics; stock code alone cannot establish issuer continuity. Each listing/delisting/transfer/capital-action interval must have event-effective time, original publication time, observation/ingestion time, correction/version chain, issuer identity, market, instrument type and immutable raw proof. For any trading decision at T, only include facts publicly available no later than T decision cutoff. Later delisting lists can be used for retrospective completeness audits, **never** as a T feature. If original publication timestamp is missing, mark `PIT_UNKNOWN` and exclude from event-sensitive strategy claims; do not substitute current API retrieval time for historic publication. Distinguish unknown, blank and zero.

## Completeness and external reconciliation

Build denominator by market × year × trading date × ordinary-share instrument, including terminal issuers and known missing sessions. Compare independently licensed official daily OHLCV against membership and corporate events. Separate no trade, suspension, exchange holiday, missing data, and malformed positive-volume/no-price rows. Reconcile independent official source totals and date-level identity, report unmatched and ambiguous records. Explicitly report that OGD #18419/#25036 are **current** snapshots, OGD #48665 has only 2026 observations, and OGD #103536 export has only two 2026 months as previously measured; none establishes the 2006–2026 PIT denominator. Do not repeat those probes merely to re-prove known coverage gaps.

## Durable backup and bounded execution acceptance

Before expanding acquisition: write raw bytes to a persistent, rights-compliant location outside 14-day Actions Artifacts; persist SHA256 manifest, source license evidence, schema version, checkpoint key and restore instructions. Verify **two separate executions** restore the same immutable bytes after fresh process state and compare SHA256 to the original manifest. A synthetic cross-run artifact restore proves mechanism only, not persistent backup. If Google Drive OAuth expired, report `BACKUP_NOT_VERIFIED`, continue safe offline tests, and block irreplaceable bulk acquisition. No secrets in logs or PR. Enforce source-run/main-SHA lease, idempotent batch keys, concurrency lock, bounded retries, rate and byte budget, stop-on-schema-drift, and per-batch integrity checks. Never overwrite raw snapshots.

## Acceptance / fail-closed decision

A source may enter **bounded research replay** only if (1) its *specific* acquisition and retention rights are documented, (2) original bytes and SHA256 match, (3) PIT issuer and event timestamps are sufficient for the intended feature, (4) denominator and corporate-action adjustments have explicit coverage metrics, (5) durable restore is independently verified, and (6) unresolved instrument and execution ambiguities are excluded or labeled. Record each gate as `VERIFIED`, `NOT_VERIFIED`, or `FAILED` with evidence URLs; no implicit pass. A source with partial historical coverage can support a clearly labeled *partial* audit, not full-market return or profitability claims.

## Next concrete verification

Find a **specific, independently licensed historical issuer listing/delisting/transfer or corporate-event dataset** with original publication dates. Read its dataset-level terms before any automated acquisition; record coverage and a bounded single-resource proof with raw SHA256 only when permitted. In parallel, verify rights-compliant durable backup/restore for previously saved raw evidence. If neither exists, keep all six external gates NOT_VERIFIED and log the exact evidence/authorization gap to Issue #9.

This document does not modify production scanner, LINE, Kronos, or workflow triggers.
