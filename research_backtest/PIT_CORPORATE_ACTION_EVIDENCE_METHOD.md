# Synthetic PIT corporate-action evidence gate (NOT a market-data validation)

This isolated, network-free validator is deliberately **fail-closed**. It does not
read actual issuer corporate events, establish a complete event feed, reconstruct
ex-rights/dividend adjusted OHLCV, authorize orders, or demonstrate profit.

A source record must have an issuer-specific immutable identifier, market, known
event type, ex-date, published timestamp, locally observed timestamp, SHA256 and
a *separately verified* dataset-specific license identifier. Timestamps must
have explicit timezone offsets; both publication and observation must be known
no later than the decision instant. Source ingestion before publication is
rejected. Capital-changing events require a positive finite adjustment factor.

The caller must independently prove issuer/day **complete_event_coverage**.
Absence of an event record is **never** proof of no corporate event. Passing
all checks produces only `EVIDENCE_ELIGIBLE_FOR_REVIEW`, always
`trade_authorized=False`. This does not establish source authenticity,
PIT universe membership, exchange execution, correct adjustment factors,
cash dividend treatment, or a corporate-action-free T/T+H path.

Next empirical gate: find a specific legitimately reusable historical
issuer-identity and corporate-event dataset, independently validate its license,
original publication timestamps, corrections and coverage; retain original
bytes and SHA256 in durable, restore-tested storage before bounded replay.
Do not scrape the restricted TPEx delisting website. All six external quality
gates remain NOT_VERIFIED; no bulk whole-market backfill is authorized.
