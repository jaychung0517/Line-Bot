# Synthetic position/cash ledger — NOT an empirical trading result

This research-only module tests position accounting and conservative refusal to
infer fills from historical OHLC, suspended/no-quote days, periodic auctions,
altered trading, or unknown session state. A synthetic execution is accepted
**only** when independently verified fill evidence and verified normal
trading status are explicitly supplied; the caller cannot use a historical
bar as such evidence. The module does not obtain brokerage executions or
historical order books, so all example fills are synthetic assertions.

Mark-to-market requires an independently verified positive close and is
never evidence of liquidity. Missing official prices remain unvalued, not
zero return. Corporate actions fail closed until original source, issuer,
effective date, entitlement, PIT publication, and adjusted accounting are
implemented and tested. No cash interest, settlement, rights issue,
dividend, price limit, queue priority, partial order fill, exchange session
calendar or tax law is assumed. The previous 2,232 source signals and
control cohorts are unchanged.

Acceptance: offline tests reject unknown/closed/halted/periodic/altered/no
quote executions, require explicit fill evidence, preserve partial-sale
cost basis and realized P&L with explicit fees, and reject unverified
corporate events. This is a *synthetic ledger QA* only; the six external
quality gates remain NOT_VERIFIED. Never enable live orders or whole-market
backfill from this test.
