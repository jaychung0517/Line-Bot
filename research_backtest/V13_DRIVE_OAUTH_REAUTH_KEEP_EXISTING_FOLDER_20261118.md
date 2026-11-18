# V1.3 Google Drive OAuth refresh recovery (2026-11-18)

Run #44295817761: FinMind 510 GETs and SHA verified, but private Drive upload failed (invalid_grant expired/revoked). The ChatGPT connected Drive authorization is different and does not fix GitHub Actions Secrets.

## Recovery already performed
PR #168 added read-only Drive preflight before provider GET. Run #44320685941 explicitly stopped at invalid grant, and FinMind GET was skipped. All three GH original/state/QA ZIPs from #44295817761 have been recovered to the prior owner-private Drive folder and checked SHA/CRC.

## Restore GitHub Actions independently and preserve old private folder
1. Check Google Cloud Auth Platform > Audience: if External/Testing, OAuth refresh tokens for Drive scopes expire after seven days. Review eligibility/policy before changing to In production; never put secrets in chat or repository.
2. On the owner's LOCAL computer, use the SAME Desktop OAuth JSON and logged-in GitHub CLI (gh auth login). In the local repository checkout execute:

    python -m research_backtest.drive_oauth_setup --oauth-client-json "/private/local/path/desktop_client.json" --repo jaychung0517/Line-Bot --existing-folder-id 1MfPoWRlPz3ltXCHcl1WoE_nBYOKtUWRp --configure-github

3. This invokes interactive Google consent locally, proves the existing backup folder accessible, writes one harmless upload probe, updates three GitHub secrets safely via CLI stdin, and keeps the original TW_VOLUME_GDRIVE_FOLDER_ID variable (no new backup folder).
4. Existing weekday Actions schedule is unchanged. Verify next preflight, source QA, independent SHA replay and Drive archive readback before declaring normal data collection restored.

This helper does not repair a revoked OAuth token without the owner's local login. No changes to production scanner, LINE, Kronos, trading or archived market data.