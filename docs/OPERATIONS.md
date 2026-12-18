# English Learning Web - operations

1. In the `english-learning-web` repository, open **Settings → Pages → Build and deployment → Source → GitHub Actions**. This is required exactly once. No custom domain is required.
2. In **Actions → Agent-S guard and deploy** confirm `check` PASS and `deploy` PASS. Your stable site is `https://ajdzl321.github.io/english-learning-web/` (not live until successful deploy).
3. On Android, open the site in Chrome. Choose your recovery private `.pem` file **on your phone**. This file must never be uploaded to GitHub or copied into a public issue. The site imports a non-exportable key and tries to remember it in browser IndexedDB; browser storage removal can require reimport.
4. Use Search, Date, Listen, 0.75× / 1× / 1.15× and Practice/Mark Wrong. Your quiz progress is local on that device only.
5. To publish a lesson, re-export the cumulative Drive dashboard to a **private local path** and run: `python -m pip install -r requirements.txt`, then `python scripts/build_encrypted.py --source /private/path/dashboard.html --public-key keys/reader_public.pem --output data/lessons.enc.json`, then `python scripts/agent_guard.py --private-key /private/path/recovery.pem --report /private/path/report.json`, then commit only `data/lessons.enc.json` after checks succeed.
6. New ciphertext triggers `check`, and if successful then `deploy`. The **same URL** is updated. Refresh the page; the browser requests new encrypted data with cache bypass.
7. Do **not** commit plaintext HTML, JSON exports, source docs, or a private PEM. Public code/URL is accessible by anyone but only someone with the private key can decrypt data. GitHub Pages is not authentication.
8. On failure, review the Action's Agent-S validation artifact (`guardian_report.json`, metadata only), fix the targeted failure and push. To roll back, revert the latest repository commit and redeploy.
9. Direct Google Drive API-to-GitHub automated sync requires the one-time scoped service account and repository secrets described below. Never grant broad account access or use the browser recovery key.

## Incremental new lesson (preferred)

Use `python scripts/add_lesson.py --source /private/new_lesson.json` and publish only the generated `data/records/<opaque>.enc.json` plus `data/additions.json`. This does not need the private key, only `keys/reader_public.pem`. The `new_lesson.json` schema is the same as one decrypted `lessons[]` entry from the historical dataset; 1 writing + 12 expansion + 4 quiz practice cards and 10 vocabulary entries are required. The publisher can add a new encrypted record without reading previous protected entries. The source JSON must remain private and must not be placed in the repository.


### Deployment reliability: three-job barrier

The workflow now runs `check → package → deploy` as separate jobs. `package` copies **only** public UI and encrypted data to `site/`, then uploads it via `upload-pages-artifact@v3`. `deploy` consumes the artifact from a separate job using `deploy-pages@v4`. This prevents the same-job artifact lookup issue observed during the first Pages activation retry and avoids publishing development scripts and documentation under the Pages URL. A failed Agent-S validation stops both later jobs.

## V1.3 automatic Google Drive collection

See `docs/GOOGLE_DRIVE_SYNC.md` for the required **one-time Google service account setup**, folder-sharing precautions, GitHub secret names, schedules, validation and rollback. Existing V1.2 functions and browser recovery key are unchanged. The service-account JSON is **never** the browser recovery PEM. Without the two required GitHub secrets, daily GitHub checks still run, but Drive collection is explicitly `NOT_CONFIGURED`.

### V1.3.2 recovery and incident checks

A successful configured sync publishes the checked snapshot even if no new
Doc was found, so a previously committed increment is not stranded after a
failed Pages deployment. The afternoon quality-only schedule remains read-only.
Review the metadata-only sync/precommit report and postcommit quality report;
if any gate fails, keep the previous deployment and fix the underlying cause.
The source of truth and user private key remain outside GitHub.
