# Google Drive OAuth setup for TW Volume Research

This repository is intended to run with a **personal Google Account/My Drive**. A raw service account, even when granted folder Editor rights, generally cannot upload new files to My Drive because service accounts have no personal Drive storage quota. The supported solution here is **user OAuth 2.0** with the narrow `https://www.googleapis.com/auth/drive.file` scope.

- One-time consent happens **locally on your computer**.
- The helper creates `TW_Volume_Research_Auto_Upload` in your **My Drive root**, uploads a non-sensitive probe to verify permission, and provides three GitHub Secrets and one GitHub variable.
- The folder is **created by this OAuth app** because `drive.file` cannot arbitrarily access a different folder created outside the app. You may manually move the app-created folder into your existing `TW_Stock_Volume_Backtest` project folder; keep the same folder ID.
- Google Drive files uploaded with your user OAuth consume **your** Drive storage, not a service account quota.
- Never send OAuth secrets, JSON keys, login codes or refresh tokens to ChatGPT or commit them into the repository.

## Step 1: Google Cloud console (Google account owner only)

1. Select an existing or separate Google Cloud project at https://console.cloud.google.com/. A dedicated project for the backup OAuth client is recommended.
2. Under **APIs & Services → Library** enable **Google Drive API**.
3. Open **Google Auth Platform → Branding**, set up a new consent app (e.g. `TW Stock Research Backup`). Under **Audience**, select **External** for a personal Gmail account and add your Google email as a test user if asked.
4. In **Data Access**, add only `https://www.googleapis.com/auth/drive.file`.
5. Under **Clients → Create Client**, select **Desktop app** and download the client JSON to your own Windows computer.
6. **Important:** External OAuth apps in **Testing** issue refresh tokens expiring after seven days. For unattended backups, in **Audience** change publishing status to **In production** as permitted by Google's review process, and re-authorize. Unverified app restrictions/verification requirements may still apply. Do not treat a testing token as permanent.

## Step 2: Windows PowerShell (local, not on GitHub Actions)

```powershell
# Requires Python 3.11 or 3.13. You can use 'py -3.13' below if installed.
winget install --id GitHub.cli -e
gh auth login
gh repo clone jaychung0517/Line-Bot
cd Line-Bot
git fetch origin research/tw-volume-phase1-20261109
git switch research/tw-volume-phase1-20261109

py -3.13 -m pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib
py -3.13 -m research_backtest.drive_oauth_setup --oauth-client-json "C:\Users\YOUR_USER\Downloads\client_secret_XXXX.json" --configure-github
```

Adjust your local Python launcher and client JSON path. The script opens a browser and asks you to consent using the Google account that owns the Drive storage. If you already cloned the repo, skip `gh repo clone` and run from its existing directory.

The optional `--configure-github` flag writes **only** these credentials directly via GitHub CLI standard input, without displaying token values:

**GitHub Secrets**

- `TW_VOLUME_GDRIVE_CLIENT_ID`
- `TW_VOLUME_GDRIVE_CLIENT_SECRET`
- `TW_VOLUME_GDRIVE_REFRESH_TOKEN`

**GitHub Variables**

- `TW_VOLUME_GDRIVE_FOLDER_ID` (public folder identifier for the new app-created folder)

If you cannot use GitHub CLI, omit `--configure-github`. The helper instead writes the required values into a private `~/.tw_volume_research/drive_oauth_secrets.json` outside the Git repo. Then manually add three Secrets and one Variable under GitHub repository **Settings → Secrets and variables → Actions**. Delete the local JSON after confirming GitHub configuration. Never copy the values into an issue, PR comment or chat.

Confirm the names, not the secret values:

```powershell
gh secret list -R jaychung0517/Line-Bot
gh variable list -R jaychung0517/Line-Bot
```

## Step 3: Manual trusted run, then verified upload

After the code is merged to the default branch (the workflow_dispatch event requires the workflow file on that branch):

1. Open **GitHub → Actions → TW Volume Research - Phase 1 (isolated) → Run workflow**.
2. Choose the default branch and the default three-stock smoke sample.
3. Set `upload_to_drive=true`. **Do not enable this on untrusted pull requests.**
4. The workflow must pass offline tests, download data, produce `events.csv`, `manifest.json` and raw CSVs, create the ZIP, upload it to the OAuth-created Drive folder, read back its MD5 and size, and report `uploaded_verified`.
5. If authorization or hash verification fails, the run fails; it **does not delete previous backups**. GitHub Artifacts are a temporary fallback.
6. Once the manual backup is verified, later research workloads can use the same uploader for scheduled or batch backups, with run IDs and immutable manifests.

## Permissions and limits

The `drive.file` scope can access app-created or explicitly app-opened files only; it does **not** grant the workflow blanket access to all your Drive files. `workflow_dispatch` uploads are an explicit opt-in, and PR events run only read-only tests without invoking the OAuth uploader.

For higher safety, rotate/revoke refresh tokens when needed; if Google OAuth is in Testing, tokens normally expire after 7 days. Drive outages, quotas or API rate limits can still cause uploads to fail. A run is complete only after a hash-verified upload and readable archive, not merely after HTTP 200.
