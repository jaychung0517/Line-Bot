# Event-driven GitHub Actions chaining — synthetic checkpoint trial

The main research process has two separate layers:

1. **Deterministic Actions (immediate):** a push to `.github/workflows/tw_volume_synthetic_checkpoint.yml` on `main` starts a bounded, synthetic-only seal run. After that run **completes successfully**, GitHub's `workflow_run` event starts a **different** restore run automatically. The source archive and independently *transported* SHA256 are uploaded as two separate immutable GitHub artifacts. The restore run downloads both with read-only Actions access, validates distinct Run IDs, checks the ZIP's SHA256, rejects unsafe ZIP entries and validates the internal file ledger. A success evidence artifact is retained for 14 days.
2. **Adaptive research (hourly):** ChatGPT's existing scheduled research monitor reads logs/PRs/issues and can propose and apply isolated research fixes after tests. **GitHub Actions cannot reason about unforeseen errors or invent and validate new research code simply because the prior workflow has completed.** The chat automation cannot run more than once per hour; the progress report remains every two hours.

## Explicit limits

- The first push-enabled run is **one-time per deliberate update** to the research-specific seal workflow; it is **not a nonstop rescheduling loop**.
- The downstream `workflow_run` only accepts successful `push` runs from `main` of the named source workflow in the same repository; it ignores PRs, cancelled/failing seal runs and manual `restore` runs. No repository write permission or secrets are granted.
- The digest is outside the ZIP and delivered as a second source-run artifact. **It is not a cryptographically independent trust anchor**: both artifacts originate in the same GitHub workflow. Do not call this a long-term or independent verified backup.
- These are synthetic fixtures, **not** a historical price database, official instrument list or real-market backtest. `durable_backup_verified=false` and `history_quality_verified=false` remain explicit.
- A manual seal/restore path remains available but is no longer required for the automatic, bounded smoke test.
- Actions Artifacts expire after 14 days; no Drive secrets, brokerage credentials, FinMind tier, production scanner, LINE or Kronos are touched.

## Validation checklist

- Offline PR CI must pass including `tests/test_research_event_driven_restore.py`.
- After a clean merge, confirm one successful `TW Volume Synthetic Checkpoint Cross-Run (isolated)` **push** run.
- Confirm its **different** downstream `TW Volume Synthetic Checkpoint Auto Restore (research only)` run completed successfully and logged `CROSS_RUN_SYNTHETIC_RESTORE_VERIFIED_ONLY`.
- Inspect source and restore run IDs, captured results, failure logs and artifact retention.
- If the trigger does not fire, stop claiming an actual two-run verification; investigate workflow_run configuration only in isolated research workflows. Do not silently downgrade to an in-run copy or advance to unverified full-market research.

Additional historical QA gates (trading calendars, delistings/code reuse, corporate actions, point-in-time and licensing/retention, independent-source crosschecks) remain separate. No large-scale backfill is enabled by this experiment.
