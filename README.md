# English Learning Web V1

A refreshable, mobile-friendly **encrypted** English learning dashboard. The public repository stores only static front-end code and an RSA-OAEP + AES-GCM encrypted collection of lessons. The private decryption key is **not** in this repository.

## Publish

1. GitHub repository **Settings → Pages → Build and deployment**.
2. Select **GitHub Actions** as publishing source, then Save. The `Agent-S guard and deploy` workflow gates publishing on its validation job.
3. Once GitHub publishes it, visit `https://ajdzl321.github.io/english-learning-web/`.
4. Select your separately supplied recovery `.pem` private key once in the browser. The app attempts to remember a **non-exportable CryptoKey** in IndexedDB on that browser. On another device or after clearing browser storage, reimport the `.pem` file.
5. Refresh the browser to fetch the latest encrypted lessons from the **same** URL.

### Updating lessons

1. For a normal new lesson, prepare a **private single-lesson JSON** using the `id/date/title/doc/tabs/cards` fields. Do not commit the JSON; new lessons are sealed individually without decrypting the old archive. To replace the initial historical archive, use the legacy full-dashboard process below.
2. With Python 3, `pip install beautifulsoup4 bleach cryptography`.
3. To **append** one lesson (preferred), run:

```bash
python scripts/add_lesson.py --source /secure/path/new_lesson.json --public-key keys/reader_public.pem
python scripts/agent_guard.py --private-key /secure/path/recovery_private_key.pem
```

Commit only `data/additions.json` and the newly created `data/records/<opaque-id>.enc.json`. GitHub Actions checks both before deployment.

For a full historical rebuild, instead run:

```bash
python scripts/build_encrypted.py \
  --source /secure/path/latest_dashboard.html \
  --public-key keys/reader_public.pem \
  --output data/lessons.enc.json
```

4. Commit **only** the resulting `data/lessons.enc.json` file for a historical rebuild; ordinary new lessons should use incremental sealed records. The public index lists opaque file paths, never titles or source text.

The public key supports unlimited future encryptions. New per-lesson sealed records can be appended with no access to the old plaintext or to the RSA private key. The RSA **private** recovery key never needs to be sent to GitHub or future lesson publishers. Do **not** place unencrypted Google Docs/HTML in the public repository or Actions logs.

## Privacy and limitations

- GitHub Pages itself is a **public website**. Data at rest is encrypted; there is no account login or server-side access restriction.
- The website's JavaScript decrypts data in your browser. The imported key is stored locally via IndexedDB when supported. The local data and key can be accessed by scripts served from this site's origin, so review and control code changes. Encryption does **not** protect against compromised/malicious website code or someone who obtains your private key.
- Keep the `.pem` file private in a secure offline backup. **Anyone with this file can read all published lessons.** If lost, you must reimport source lessons and rotate the key pair.
- Progress markings are saved only to this device's local storage, not synchronized across devices.
- GitHub/Pages must have finished publishing before a browser refresh can show new lessons. The data fetch bypasses normal cache.
- The source of truth remains your original Google Docs/Drive archive. This project changes none of the existing research repositories.

## Verification

Run `python tests/test_pipeline.py` locally. CI checks that the public repository includes an encrypted lesson dataset, that the schema is valid, and that the private PEM key or plaintext source isn't being committed.

## Release supervision

`Agent-S` is a deterministic release supervisor that checks scope, privacy, key fingerprints, encrypted dataset envelopes, incremental manifest referential integrity, JavaScript syntax, and UI control contracts. It executes on every push and (best effort) daily via GitHub Actions. A failed check blocks the deploy job. Local verification with `--private-key` also decrypts and reconciles lesson/quiz counts, and `tests/test_browser_smoke.py` exercises the UI with mocked browser cryptography when real browser navigation is restricted. See `docs/DECISIONS.md`.

## V1.3 · Google Drive autonomous incremental sync

New `#영어기록` lessons saved as native Google Docs in the designated folder can be collected by the nightly **Agent-S** GitHub Action. The workflow reads only the shared folder using a dedicated read-only Google service account, converts fully structured lessons, encrypts each new lesson with the existing RSA **public** key, verifies the unchanged baseline and new additions, and publishes the encrypted changes. The old 16 lessons and existing browser private-key workflow are unchanged. With missing credentials, sync explicitly reports `NOT_CONFIGURED` and does not claim automation success.

Set up is in [`docs/GOOGLE_DRIVE_SYNC.md`](docs/GOOGLE_DRIVE_SYNC.md). Never commit any Google credentials or original learning text.

## V1.3.2 · Agent-S first-live-append hardening (V1.4 validation)

The first real append revealed a test fixture that copied a populated production
manifest without its encrypted files. The regression suite now creates synthetic
manifests and tests two consecutive appends, duplicate prevention, and deliberate
ledger errors without reading real lesson contents. Agent-S S13 compares the
pre-sync Git tree with the proposed update to reject mutation of the original
archive, key, prior sealed records or unrelated files. A configured, successful
sync with no new Docs also republishes the checked encrypted snapshot to recover
a previous incomplete Pages deployment. Schedules and the source format are
unchanged; a green synthetic CI run is not proof of live Drive/Pages or browser
decryption. See [the verification checklist](docs/GOOGLE_DRIVE_SYNC.md).


## V1.3.3 · compact lesson navigation

The date-based lesson list opens with at most three matching records. Expand to
show every matching record, or collapse while keeping the selected lesson visible.
Date and text filters search the entire archive, not just the three visible
records. The expanded mobile list scrolls within a limited height. Existing
encrypted records, keys, schedules and practice features are unchanged.
