# TWSE ex-post annual termination definition comparison

Independently replay two existing official-source GitHub Artifacts:
FSC open-licensed annual OGD #103534, run 43139754730 (2015-2025:
67 company-level annual termination counts), and TWSE historical
termination source, run 43011367739 (265 ex-post dated securities
in 2001-2026). This is READ-ONLY, no market HTTP request.

Overlapping 2015-2025 years: 82 retrospective security-event records,
69 with four-digit codes and 13 with other-length codes. Aggregate
FSC reports 67 terminations. After a four-digit-only length filter,
2016, 2017, 2019 and 2022 remain different. These are REVIEW LEADS,
not a verified missing-company total. Code length is not security
type or proof of ordinary-share issuer identity. Count definitions,
merger/relisting and record timings require source-level qualification.

The output provides original-hash-pinned year totals and individual
review records with explicit unverifiable PIT/ordinary-share flags.
Valid evidence returns STOP_REVIEW_REQUIRED exit 3, not full market
authorization. Bad hashes/files/claims return STOP_ERROR exit 2.

Artifact retention is only 14 days, not durable storage.
No production scanner, LINE, Kronos, restricted TPEx crawl or trading.
