# English Learning Web V1

A refreshable, mobile-friendly **encrypted** English learning dashboard. The public repository stores only static front-end code and an RSA-OAEP + AES-GCM encrypted collection of lessons. The private decryption key is **not** in this repository.

## Publish

1. GitHub repository **Settings → Pages → Build and deployment**.
2. Select **Deploy from a branch**, **main**, **/(root)**, then Save.
3. Once GitHub publishes it, visit `https://ajdzl321.github.io/english-learning-web/`.
4. Select your separately supplied recovery `.pem` private key once in the browser. The app attempts to remember a **non-exportable CryptoKey** in IndexedDB on that browser. On another device or after clearing browser storage, reimport the `.pem` file.
5. Refresh the browser to fetch the latest encrypted lessons from the **same** URL.

### Updating lessons

1. Export the latest English cumulative Google Drive dashboard to a trusted local HTML file. **Do not commit the HTML** (it contains private content).
2. With Python 3, `pip install beautifulsoup4 bleach cryptography`.
3. Run:

```bash
python scripts/build_encrypted.py \
  --source /secure/path/latest_dashboard.html \
  --public-key keys/reader_public.pem \
  --output data/lessons.enc.json
```

4. Commit **only** the resulting `data/lessons.enc.json` file to `main`. Pages will republish after the push. You may use the connected GitHub app to upload this file instead of local Git.

The public key supports unlimited future encryptions. The RSA **private** recovery key never needs to be re-shared with the data publisher. This allows the English lesson workflow to update the ciphertext without learning your decryption key. Do **not** place unencrypted Google Docs/HTML in the public repository or Actions logs.

## Privacy and limitations

- GitHub Pages itself is a **public website**. Data at rest is encrypted; there is no account login or server-side access restriction.
- The website's JavaScript decrypts data in your browser. The imported key is stored locally via IndexedDB when supported. The local data and key can be accessed by scripts served from this site's origin, so review and control code changes. Encryption does **not** protect against compromised/malicious website code or someone who obtains your private key.
- Keep the `.pem` file private in a secure offline backup. **Anyone with this file can read all published lessons.** If lost, you must reimport source lessons and rotate the key pair.
- Progress markings are saved only to this device's local storage, not synchronized across devices.
- GitHub/Pages must have finished publishing before a browser refresh can show new lessons. The data fetch bypasses normal cache.
- The source of truth remains your original Google Docs/Drive archive. This project changes none of the existing research repositories.

## Verification

Run `python tests/test_pipeline.py` locally. CI checks that the public repository includes an encrypted lesson dataset, that the schema is valid, and that the private PEM key or plaintext source isn't being committed.