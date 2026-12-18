# V1.3 Google Drive → encrypted GitHub Pages sync

## Goal

On a successful new `#영어기록`, the authoritative lesson is stored as a **native Google Doc** inside a dedicated Google Drive folder. The scheduled workflow reads only that folder, creates **one new encrypted file** per new lesson, and updates the manifest. It then tests, commits and publishes the changes to the same GitHub Pages address. No personal story, original writing, corrected sentence, draft or private RSA key is committed as plaintext.

## One-time authorization (must be performed by the Google account owner)

Google authentication in ChatGPT is **not available to GitHub Actions automatically**.

1. In [Google Cloud Console](https://console.cloud.google.com/), select a project intended only for this English learning sync. Enable **Google Drive API** and **Google Docs API**.
2. Create a dedicated **service account** with **no project administrator or domain-wide delegation roles**. If allowed by your Google organization, create a JSON key for this service account. **Do not paste the key into ChatGPT, a GitHub issue, a commit, or chat messages.** Keep the original private and delete copies you no longer need.
3. Share only the existing English lesson source folder in Google Drive with the **service account email**, granting **Viewer** access. Source folder ID is the one already used for the user's dated Google Docs. External sharing restrictions may require approval by the organization; do not bypass them.
4. In GitHub → `ajdzl321/english-learning-web` → **Settings → Secrets and variables → Actions** → *New repository secret*, create:
   - `ENGLISH_DRIVE_SA_JSON`: entire JSON service-account key contents (private, repository secret).
   - `ENGLISH_DRIVE_FOLDER_ID`: exact native Google Drive English learning source folder ID (repository secret, not URL).
5. In GitHub → Actions → **Agent-S guard, Drive sync and deploy** → **Run workflow** on `main`, inspect `sync`, `check`, `package`, `deploy`. With no new Docs, `sync` reports `NO_CHANGES`, and check still passes. To verify actual new-lesson publishing, add one valid daily Google Doc to the shared folder and run again.

**Never upload the browser recovery PEM to GitHub.** The service account **JSON** grants read access to the Google Drive folder; the browser recovery **PEM** decrypts website lessons. These are distinct secrets and should never be confused.

If Google Cloud blocks downloadable JSON keys, do not disable an organization policy to make this work. A future Workload Identity Federation authentication route can be implemented instead; it requires independent cloud-side configuration.

## Automatic schedule

- **00:37 Asia/Seoul every day** (`37 15 * * *` UTC): scan authorized Docs, add encrypted new lessons, precommit Agent-S checks, commit, postcommit check, package, deploy.
- **15:00 Asia/Seoul every day** (`0 6 * * *` UTC): run Agent-S read-only checks; does not need Google secrets.
- **Any manual push to main**: run tests, package and deploy, without touching Google credentials.
- **Any PR**: run tests without Google secrets; do not deploy.
- **Manual workflow_dispatch on main**: try the sync flow, or display a missing-credentials warning if not configured.

GitHub schedules are best-effort; actual run times can differ. The `GITHUB_TOKEN`-created encrypted-data commit **does not trigger a separate push workflow**; this workflow packages and deploys the new commit in the *same* run.

## Data invariant and fail-closed behavior

- Baseline 16 lesson identities are represented only as SHA-256 fingerprints in `data/baseline_docs.sha256.json`; their original encrypted lesson archive is untouched.
- The service account must see all 16 baseline Docs in the shared folder, otherwise sync aborts with no Git commit. This detects wrong folder sharing, missing pages, and incomplete lists.
- New Docs must have `YYYY-MM-DD_영어작문_*` names, exactly one complete writing item, 10 expressions, 12 expansions, and 4 quizzes. Unrecognized or incomplete new records stop sync rather than publish partial or invented study material.
- New Doc ID controls the immutable filename. Existing encrypted records are never overwritten, and repeated scans do not fetch already-processed new Docs.
- Plaintext is held only in process memory; staging contains encrypted envelopes only. The output report has counts/status only.
- A malformed entry, transient API failure, missing source, duplicate, or Agent-S failure blocks the update. The previously deployed website continues to serve.
- Repo Pages artifact contains only front-end files, encrypted baseline, encrypted increments, and manifest. No scripts/credentials/reports/recovery key are deployed.
- Missing secrets are explicitly marked `NOT_CONFIGURED`. A green code-check run **does not prove Google Drive synchronization was activated**.

## Rollback and incident response

If sync fails, look at the GitHub workflow `sync` and `check` step names and metadata-only report. Do not print document contents or secrets while debugging. For Google key compromise, revoke the service-account key at Google Cloud, rotate the GitHub repository secret, and review account access logs. To undo an accidental *encrypted* append, revert the commit (do not destroy the archived original Google Docs), then rerun Agent-S and deploy.

## Operational cost and permissions

GitHub Pages for this public repository and GitHub-hosted standard Actions are intended to use free allowances. Google Drive/Docs APIs are used only to read metadata and Docs in a single shared folder. No paid AI model, voice API, domain or private hosting is introduced. Check actual Google/GitHub billing configuration before claiming that the entire account is always at zero cost.

Relevant vendor documentation:
- https://developers.google.com/workspace/guides/create-credentials
- https://developers.google.com/workspace/drive/api/guides/search-files
- https://developers.google.com/workspace/docs/api/auth
- https://docs.github.com/en/actions/concepts/security/github_token


## Agent-S: safe failure codes (V1.3.1)

Manual workflow dispatch runs Google authorization and Drive sync on `main`.
The job now prints a **controlled error code**, never raw provider responses,
JSON credentials, access tokens, Google document IDs, titles or lessons.
A failed sync blocks all subsequent deployment jobs; the existing site remains intact.

- `CREDENTIAL_JSON_INVALID`: the GitHub secret is not valid whole JSON; re-add the full downloaded JSON text, not its filename.
- `CREDENTIAL_JSON_NOT_SERVICE_ACCOUNT`: a different OAuth credential type or incomplete key was copied.
- `CREDENTIAL_KEY_INVALID`: malformed/unusable private key or required service-account fields are invalid; create a fresh service-account JSON key and rotate the secret privately.
- `GOOGLE_TOKEN_EXCHANGE_FAILED`: the service account could not obtain an OAuth token; examine Cloud account/key status and organization restrictions, not the PEM browser recovery key.
- `DRIVE_FOLDER_ID_INVALID`: the folder secret is not a raw Drive folder ID.
- `DRIVE_HTTP_403`: Drive API forbidden; check Drive API enablement, organization policy, and project/service-account access; do not broaden general access.
- `DRIVE_HTTP_404`: invalid/unavailable Drive endpoint or source configuration; verify the folder ID.
- `DRIVE_HTTP_400` / `DRIVE_HTTP_401`: malformed query or authentication rejected; contact Agent-S for code-level inspection before editing credentials.
- `BASELINE_DOCS_NOT_VISIBLE visible_docs=N missing_baseline=M`: the reader did not see all 16 baseline Docs. Share the original **Daily Records** folder directly with the service account as **Viewer**, verify correct folder ID and its 16 original documents. Counts reveal no names or IDs.
- `DOCS_HTTP_403` / `DOCS_HTTP_404`: metadata listing succeeded, but a newly discovered Doc cannot be opened; check Google Docs API and file permissions.
- `NEW_DOC_FORMAT_UNSUPPORTED`: a newly discovered Daily Record lacks the required complete 10/12/4 learning structure; do not publish partial data.
- `LOCAL_ENCRYPTED_LEDGER_INVALID`: existing sealed record bookkeeping is inconsistent; do not edit or delete source data to bypass the guard.
- `UNCLASSIFIED_FAILURE`: a remaining unclassified error; stop and investigate the latest error path without printing provider exceptions.

After the code patch, **run the workflow again manually**. A simple git push runs
only local CI and does not use Google secrets, by design. The first coded failure
pinpoints the next correction. Never paste the JSON key into an issue, screenshot,
GitHub discussion, chat, or a log.

## V1.3.2 development acceptance and V1.4 real-record verification

Development checks (no Google secrets or private reader key): isolated synthetic
fixtures; first append, second append without changing prior ciphertext; repeat
scan without refetch or duplicate; bad format, incomplete baseline, missing or
orphan record fail closed; precommit Git transition guard (S13). Agent-S publishes
no original source material. The existing scheduled times and strict single-writing
format remain unchanged.

A successful configured sync republishes its checked main snapshot even when
the scan reports `NO_CHANGES`; this deliberate idempotent retry lets the next
nightly sync recover a data commit whose Pages deployment did not finish.
Quality-only schedules, PRs, failed checks and unconfigured syncs do not deploy.
The Google service credentials are scoped to the collection step; validation and
commit are separate. Metadata-only sync and precommit reports are retained for
seven days.

For V1.4, inspect the next actual scheduled/authorized sync before claiming
completion:
1. Confirm one new valid source lesson (17 visible Docs) and `APPENDED` with
   one encrypted increment. Every precommit Agent-S gate including S13 must pass.
2. Confirm committed manifest count 1, baseline archive, baseline hashes and
   public key unchanged; all four jobs (`sync/check/package/deploy`) succeed.
3. Refresh the fixed Pages URL on the user's trusted device. Confirm 17 total
   lessons and actual decryption; verify speaking practice and quiz. Never upload
   the reader private PEM to CI.
4. Next scheduled repeat: `NO_CHANGES`, unchanged manifest and record bytes,
   successful idempotent deploy. Then add one genuinely new study record; expect
   18 source Docs and two sealed additions with the first addition unchanged.
If any gate fails, stop and inspect safe diagnostics. Do not bypass the guard,
rebuild the baseline, delete source Docs or relax the parser to force success.
