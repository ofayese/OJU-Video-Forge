# Windows Code Signing and Secure Update — Readiness and Owner Decision

**Status:** signing pipeline CONFIGURED · certificate PENDING_OWNER · updates DISABLED
**Date:** 2026-12-07
**Scope:** OJU Video Forge Windows desktop (Electron 42 / electron-builder 26)

This document is the owner decision record for turning the unsigned development
release candidate into a trusted, updatable release. Nothing here purchases,
provisions, or fabricates a signing identity. It records what is already wired,
what an owner must decide/provide, and how to activate it safely.

## 1. Current state (verified)

| Item | State | Evidence |
| --- | --- | --- |
| Signing hook wired | Yes | `desktop/electron/package.json` `win.signtoolOptions.sign` → `scripts/sign-if-configured.js` |
| SHA-256 digest + RFC 3161 timestamp | Yes | `sign-if-configured.js` (`/fd SHA256`, `/tr`, `/td SHA256`) |
| PFX or cert-store thumbprint support | Yes | env `OVF_SIGNING_PFX_PATH`+`OVF_SIGNING_PFX_PASSWORD` or `OVF_SIGNING_CERT_THUMBPRINT` |
| No-op when unconfigured | Yes | logs "Leaving unsigned", never fabricates a signature; test `updater.test.js` |
| Delivered installer signature | **NotSigned** | `Get-AuthenticodeSignature` on `release-m6/OJU Video Forge-0.1.0-setup.exe` |
| `publish` channel | **null** | `package.json` `build.win.publish: null` (no accidental feed) |
| Update policy | DISABLED | `src/updater.js` `evaluateUpdatePolicy` (needs signing + HTTPS feed) |

`publisherName: "OJU Video Forge"` in `package.json` is a **display string only**;
it is not a signature and must never be read as one.

## 2. Supported Authenticode methods (choose one)

| Method | Private key custody | SmartScreen | Notes |
| --- | --- | --- | --- |
| **EV certificate in HSM / cloud signing** (DigiCert KeyLocker, SSL.com eSigner, Azure Trusted Signing) | Never leaves HSM; CI calls the signing service | Immediate reputation | **Recommended.** Key never on a runner. |
| **OV certificate, cloud/HSM** | HSM-backed | Reputation ramps up | Acceptable; slower first-run trust. |
| **OV certificate, PFX file** | Key file on disk / secret store | Reputation ramps up | Least preferred; key material risk. |
| Self-signed / test cert | Local | N/A | Development only; never for release. |

Preferred integration: a cloud signing service invoked from CI, so
`OVF_SIGNING_*` secrets are short-lived service credentials, not a long-lived PFX.

## 3. Owner decisions required to activate signing

1. **Certificate type:** EV (recommended) or OV; cloud/HSM-backed (recommended) or
   PFX file.
2. **Legal publisher identity:** the exact legal entity name that must appear in
   the signature (do **not** invent one). This is the certificate Subject / CN.
3. **Timestamp authority:** default `http://timestamp.digicert.com`
   (override via `OVF_SIGNING_TIMESTAMP_URL`).
4. **When CI signs:** tag builds only, or every release-candidate build.
5. **Secrets to provision** on a protected GitHub Environment (never on fork PRs):
   - Cloud/HSM: service credentials per the chosen provider.
   - PFX: `OVF_SIGNING_PFX_PATH`, `OVF_SIGNING_PFX_PASSWORD`.
   - Cert store: `OVF_SIGNING_CERT_THUMBPRINT`.

## 4. Activation procedure (after credentials exist)

1. Add the signing secrets to a **protected environment** in GitHub (required
   reviewers; no pull-request access).
2. Re-enable the `env:` block in `.github/workflows/ci-desktop.yml`
   `desktop-package` step (currently commented with the reason "no certificate").
3. Run a release build. **Expected:** `signtool` signs the EXE and installer with
   SHA-256 + RFC 3161 timestamp.
4. Verify: `Get-AuthenticodeSignature '…setup.exe'` → `Status: Valid`, and
   `signtool verify /pa /v '…setup.exe'` passes.
5. Only then may the artifact be labeled **signed**. The About dialog and release
   notes must be updated from "unsigned development release candidate".

The signing hook and its tests already guarantee that an unconfigured build is
**unsigned**, so an unsigned artifact cannot be mislabeled as signed by the tool.

## 5. Secure update mechanism — DISABLED by design

`src/updater.js` implements the policy layer; `test/updater.test.js` proves:

- Updates enable **only** with a verified signing configuration **and** a valid
  HTTPS feed; otherwise the state is `disabled` with a reason.
- Insecure (`http://`) feeds are rejected unless an explicit development flag is
  set; credentials in the feed URL are rejected.
- `build.win.publish` is `null` — there is no public update feed.

### Update safety properties to preserve at activation

| Property | Where enforced |
| --- | --- |
| Updates disabled without trusted signing | `evaluateUpdatePolicy` (requires `signingConfigured`) |
| Feed must be HTTPS | `validateUpdateFeedUrl` |
| No credentials / arbitrary redirect in feed | URL validation rejects userinfo; electron-updater uses the configured origin |
| Update integrity verified | electron-updater verifies the signed installer; `verifyUpdateCodeSignature` available in win config |
| No silent downgrade | electron-updater refuses a version lower than the installed one by default; keep `allowDowngrade: false` |
| Projects survive upgrade | NSIS `deleteAppDataOnUninstall: false`; user data under `%APPDATA%` |
| Failed-update recovery | Documented below |

### Owner decision required for the update channel

1. **Distribution channel:** GitHub Releases (private or public) vs a self-hosted
   HTTPS feed. This is a separate owner decision from signing.
2. **Channel policy:** stable-only, or stable + beta; who promotes a build.
3. **Rollback policy:** whether a signed downgrade is ever permitted (default: no).

### Failed-update recovery (documented now, before activation)

1. The app must not delete the running version until the new one is verified.
2. If an update fails to install, the previous version remains launchable.
3. Recovery: reinstall the last known-good signed installer (hash from its
   `SHA256SUMS.txt`); user data under `%APPDATA%\OJU Video Forge` is untouched.
4. Do not enable auto-apply; require explicit user action until the channel has a
   proven rollback.

## 6. What is NOT done (owner-gated)

- No certificate purchased or provisioned.
- No publisher identity invented.
- No update feed created or enabled.
- No public release published.

These remain the genuine owner-controlled prerequisites for a trusted release.
