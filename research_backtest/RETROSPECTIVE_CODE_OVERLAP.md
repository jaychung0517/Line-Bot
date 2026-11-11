# Three-source historical security-code overlap audit (non-PIT)

This **read-only, source-verified** experiment compares **already archived**
GitHub Actions artifacts. It does not contact TWSE, TPEx, MOPS, FinMind,
broker APIs, or any other market data endpoint.

## Immutable research inputs

| Source | Previous run | Content | Rights / scope |
| --- | --- | --- | --- |
| [OGD #25036](https://data.gov.tw/dataset/25036) | [43118031373](https://github.com/jaychung0517/Line-Bot/actions/runs/43118031373) | Current TPEx company CSV: code, name, registration ID, **observed** OTC listing date | Specifically licensed open-data current snapshot only |
| TWSE termination history | [43011367739](https://github.com/jaychung0517/Line-Bot/actions/runs/43011367739) | 265 retrospective termination notices | Historical **ex-post** leads; not an ordinary-share denominator |
| TPEx five sampled termination pages | [43016895516](https://github.com/jaychung0517/Line-Bot/actions/runs/43016895516) | Five nonrandom pages, at most 43 entries out of `totalCount=583` reported | **Already obtained, restricted website evidence**; no further website retrieval, no bulk redistribution claim |

A single research-only workflow
`.github/workflows/tw_volume_code_collision_audit.yml` downloads **only
these existing internal artifacts** with read-only GitHub Actions permission.
It independently checks source manifests, declared rights, original raw bytes,
SHA256, file sizes, source row counts, page offsets and retrospective/PIT flags.
No more TPEx website requests are permitted by this workflow.

## Interpretation

The output pairs **matching code strings** between current and
terminated-listing sources. A repeated code can mean the same issuer
moving between boards, a renamed company, identifier reuse or a false
positive due to different observation periods. **No historical identity,
transfer, issuer equality or code reuse is proven** without independent
registration-ID joins, issuer lifecycle and dated official announcements.

- Today's TPEx 897 issuer snapshot is **not** a point-in-time membership
  register for any older session.
- A TWSE terminated listing can later move to TPEx and share a code;
  whether that happened must be checked with official dated records.
- The 43 sampled TPEx termination rows are nonrandom and cannot establish
  the completeness, absence, or denominator of the official 583 count.
- A code *not* found among the 43 does **not** mean the issuer was never
  terminated or was continuously listed.
- This is not a trading signal, win rate, backtest, or investment advice.

## Acceptance / failure

An independent gate rereads every source and the output candidates,
checks SHA256 integrity, and deliberately finishes
`STOP_REVIEW_REQUIRED` if the code-only audit is reproducible.
A corrupted/missing/expired source artifact, ambiguous source identity,
unverified PIT flag or extra source row fails `STOP_ERROR`.

Output retains **only candidate code strings and aggregate counts**
plus source-manifest digests and stop reasons, not duplicate copies of
the larger original CSV/HTML/JSON source files. The prior GitHub Artifacts
and resulting report expire after 14 days unless independently backed up.
Re-running the hardcoded one-time retrieval after original artifacts
expire will fail; this is an explicit evidence-retention issue, not a
reason to quietly substitute a fresh or unauthorized dataset.

## Next hard requirements before real backtests

Use a separately licensed historical issuer listing/unlisting interval
source (issuer registration ID and changes, preannouncement availability),
verify exchange transfers and corporate actions, then reconcile official
daily prices, sessions, halts and data rights. No future-date labels may
enter T-1 features and no 10–20-year full-market return claim may be
made from this three-source retrospective comparison.

Research program entrypoint:

`python -m research_backtest.retrospective_code_collisions --current prior/current-tpex --twse prior/twse-delisted --tpex-sample prior/tpex-delisted-sample --out identity-overlap-output`

No production scanner, LINE, Kronos, or unrelated workflows are modified.
