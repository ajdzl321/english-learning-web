# Scope decisions - English Learning Web

- **Goal:** on a phone, revisit all English lessons at one stable URL with browser refresh, speaking practice, audio playback, and quiz.
- **Boundary:** source-of-truth is Google Drive; publication is an encrypted *derived* artifact. Existing GitHub projects and Drive files are not modified by this repository.
- **Privacy:** the website is public, all user-written lesson text is encrypted using random AES-256-GCM key wrapped in RSA-OAEP-SHA256; private PEM recovery key must not be committed or pasted into Actions.
- **Agent-S:** checks repository scope, secrets, ciphertext schema/key fingerprint, UI controls, JavaScript syntax, test runner, and limits deploy to `needs: check`. GitHub Actions runs on push and scheduled best-effort daily.
- **Data updates:** encrypt source HTML locally or in a trusted ChatGPT execution, using only the public key, then commit the new encrypted JSON. Do not publish source HTML.
- **Out of scope (deferred):** direct Google Drive OAuth token connection; automated server-side private source sync; multi-user login; cross-device quiz sync; stock/real estate research integration.
- **Deployment precondition:** in Settings > Pages choose **GitHub Actions**. Pages creation/administration is a one-time user action. Until configured, guard can pass while deploy fails with a Pages configuration error.
- **No assertion of autonomous monitoring outside GitHub Actions:** schedules are best-effort and should be verified from the Actions run history.
- **Incremental publishing (required):** per-lesson AES/RSA envelopes referenced only by opaque paths in `data/additions.json` avoid re-encrypting the historical archive for every new lesson; no decryption key required to append. Agent-S rejects missing/orphan/duplicate files.