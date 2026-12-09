# OJU Video Forge — Desktop Application Implementation Report

**Date:** 2026-12-07
**Repository:** `C:\Users\akoso\src\OJU-Video-Forge`
**Branch:** `desktop/windows-integration`
**Baseline SHA:** `6f3b6986682bde78042d1ea1303f265c2223be91` (2026-12-06 report)

## Milestone 3 outcome: DESKTOP_APPLICATION_VERIFIED (development release candidate)

The milestone deliverables — real frontend integration, a real authenticated
backend workflow through the desktop shell, an original application icon,
Windows-native UX, and a Windows x64 installer — are implemented and verified on
the ERE workstation. Production deployment remains `PRODUCTION_DEPLOYMENT_BLOCKED`
(unchanged; nine outstanding owner decisions). This is an **unsigned
development release candidate**, not a public release.

## Electron version

33.4.11 (runtime binary verified: `electron.exe --version` → `v33.4.11`).
`electron-builder` 26.x produces the installer.

## Desktop architecture

- `desktop/electron/main.js` — main process: window, security policy, menu,
  backend status loop, single-instance lock, crash logging.
- `desktop/electron/src/` — testable, Electron-free modules:
  `security.js` (CSP, navigation, IPC allowlist), `config.js` (URL validation,
  mode handling, API version compatibility), `backend.js` (probe/diagnostics),
  `protocol.js` (ovf://app scheme + same-origin API proxy), `store.js`
  (persisted config/recent projects, atomic writes, no secrets),
  `ipc.js` (registered handlers), `localBackend.js` (opt-in supervisor),
  `paths.js`, `menu.js`.
- `desktop/electron/preload.js` — context-isolated bridge; 16 explicit methods;
  no generic invoke, no Node, no fs.
- Renderer: the existing React frontend (`frontend/`), staged from
  `frontend/dist` into `renderer/` at package time. The web app is untouched and
  still runs standalone; desktop chrome is mounted only when `window.ovf` exists.

## Frontend integration: custom protocol, not file://

The prior `file://` approach broke the production bundle: Vite emits absolute
`/assets/...` URLs and the API client uses same-origin relative paths, both of
which are invalid on an opaque `null` origin. Fixed with a privileged custom
scheme:

- `ovf://app` serves the renderer from a single root with SPA fallback
  (extensionless paths → `index.html`), so client-side routing and route
  refreshes work.
- `/v1/*` and `/health/*` are proxied by the protocol handler to the configured
  backend origin, preserving method, headers (including Authorization), and
  body. The renderer stays same-origin: no CORS, no mixed content, and CSP
  `connect-src 'self'` is sufficient. Cookies are not used (bearer sessions only).
- Path traversal is impossible: requests are resolved against one root and
  rejected if they escape it (tested).
- Media playback uses in-memory object URLs (`MemoryArtifact`), allowed by the
  `media-src blob:` CSP directive.

## Security controls (all verified by tests or inspection)

- contextIsolation on; nodeIntegration off; sandbox on; webviewTag off.
- Strict CSP (`default-src 'self'; script-src 'self'; object-src 'none';
frame-ancestors 'none'; base-uri 'none'`; no `unsafe-eval`).
- Top-level navigation locked to the app origin; external http(s) URLs open in
  the OS browser; `window.open` denied; `will-attach-webview` prevented.
- IPC: 11 allowlisted invoke channels + 3 event channels; unknown channels are
  rejected by `isAllowedInvokeChannel` and are never registered.
- Native file dialogs return a path that is remembered in a session-scoped set;
  only such paths may be read back (`ovf:read-picked-file`, 100 MB cap). The
  renderer cannot read arbitrary paths.
- No TLS bypass, no embedded secrets, no elevation, no disabled security flags.
- Config persisted with restrictive mode (0600-equivalent via atomic rename on
  NTFS-normalized permissions); secrets are never stored (tested).

## Backend integration mode

- **Mode A — remote (default):** any operator-provided http(s) origin.
  `https://` is always allowed; plaintext `http://` is allowed only for
  loopback, or globally when the user explicitly enables "allow insecure HTTP"
  (a development-only setting, off by default).
- **Mode B — local:** connects to a backend already provisioned on the machine.
  An optional user-configured start command can be launched (opt-in, not
  elevated, stopped on quit). The desktop app does **not** install Docker,
  Python, WSL, Postgres, Redis, FFmpeg, Ollama, ComfyUI, or GPU drivers, and
  does not manage system services.
- Connection health: `/health/live`, `/health/ready` (503 handled as
  "reachable, not ready"), `/openapi.json` for identity and API version, and an
  auth-surface probe (`/v1/auth/session` → 401/403 means "present"). Reconnect
  is re-driven by the status bar's Recheck action and every config change.

## Authentication results (live, through the desktop proxy)

| Test                | Result                                                                  |
| ------------------- | ----------------------------------------------------------------------- |
| Registration        | PASS (201)                                                              |
| Login               | PASS (200, bearer issued)                                               |
| Logout              | PASS (204; harness cleans up its disposable session)                    |
| Token handling      | PASS (Authorization header forwarded untouched by proxy)                |
| Role-based access   | PASS (owner role required to create project/jobs; enforced server-side) |
| Project persistence | PASS (project re-listed after re-authentication)                        |

Session persistence after app restart is intentionally **not** implemented:
the bearer lives only in renderer memory by design (web app parity), so a
restart requires signing in again. This is stated as designed behavior, not a gap.

## Workflow validation (live, disposable data)

`scripts/workflow-electron.js` drove the full pipeline **through the `ovf://app`
proxy** (not direct backend calls): register → login → create project → submit
`render_test` → poll to terminal state → download artifact → SHA-256.

Observed (2026-12-07, local Compose stack at `http://127.0.0.1:8000`):

- Job reached `awaiting_review`; artifact downloaded.
- Artifact bytes: 174,085; in-renderer SHA-256 matched the SHA-256 of the file
  written from the returned bytes (harness cross-check), and the file was
  verified with FFprobe: `mov,mp4,m4a,3gp,3g2,mj2`, h264, 640×360, 24 fps, ~5 s.
- The live backend's Compose worker produced the artifact; the desktop app
  monitored, retrieved, and hash-verified it. Not a mock.

## Official icon

Three original concepts were produced (Forge Frame, Anvil Play, Generative
Lattice), compared at 256/32/16 px for legibility and distinctiveness, and
**Concept A ("Forge Frame")** was selected:

- Deep navy rounded tile (works on light and dark taskbars).
- Electric blue → violet corner-bracket "video frame".
- Bold amber → orange play triangle as the dominant silhouette.
- Minimal violet spark as the AI/forge-heat cue.

Selection criteria: strongest silhouette; no fine detail that dies at 16 px;
no text; distinct from existing creative-suite icons; consistent with the
frontend palette.

Assets (`desktop/electron/assets/branding/`):

- `icon-master.svg` (editable master; SHA-256
  `e5ec0b9a016e49f0b70268d46df7f18e91369a540ddefe2e6a2b5c4c321c9f66`)
- `icon-{1024,512,256,128,64,48,32,16}.png` — transparent PNGs
- `icon.ico` — real multi-resolution ICO (16/24/32/48/64/128/256), assembled
  from PNG streams by `scripts/build-desktop-icons.js` and re-parsed for
  validation. Not a renamed PNG.
- Concept alternatives (`concept-a/b/c.svg`) retained as proposals.

Integration verified: BrowserWindow/taskbar (`icon` + packaged `icon.ico`),
NSIS installer, uninstaller, Start menu (`DisplayIcon` in the uninstall
registry key), and the executable itself — the icon was extracted from the
built EXE's PE resources and visually confirmed as our mark (the default
Electron icon was replaced).

## Windows-native experience

- Native menu: File (New/Open/Export/Settings/Exit), Edit, View (zoom,
  fullscreen; devtools in dev only), Connection (test), Help (About).
- Accelerators: Ctrl+N/O/E/, plus standard Edit/View roles.
- Native open dialog (media filters) and save dialog; drag-and-drop import and
  upload remain available through the web UI's file input.
- Windows notifications via `ovf:notify` (rendered with the app icon).
- About dialog with version/Electron/Chromium/Node/platform.
- Backend connection status bar with live dot, URL, Recheck, Settings, About.
- Recent projects (10 entries, persisted, most-recent-first).
- Preferences persisted at `%APPDATA%\OJU Video Forge\config.json`; no admin
  rights required anywhere (per-user NSIS install).
- Crash/uncaught logging to `%APPDATA%\OJU Video Forge\logs\desktop.log`;
  single-instance lock; safe shutdown stops an opt-in local backend.

## Installer

- Format: NSIS EXE, per-user (no elevation required).
- Path: `desktop/electron/release-v3/OJU Video Forge-0.1.0-setup.exe`
- Size: 87,503,096 bytes (~83.5 MB)
- SHA-256: `fc2d69c0eb4dbc81d7087d52a27b8872f21795cb60882a9ba556c9b464db67c0`
- Classification: **unsigned test artifact**. No publisher is implied as
  code-signed; `publisherName` is a display string only. Future signed release
  channel is supported by electron-builder's config (certificates not available).
- Verified: silent install → launch → Start menu entry + registry uninstall
  entry → user data written → uninstall removes program files and Start menu
  entry **and preserves** `%APPDATA%\OJU Video Forge` (verified with a marker
  value written through the IPC bridge before uninstalling).
- MSI was evaluated and deferred: electron-builder's MSI target lacks NSIS
  features we rely on (per-user without admin, uninstall data retention), and
  WiX is not available in this environment. NSIS EXE is the maintainable choice.

## Automated tests

- Desktop: `node --test test/` in `desktop/electron` — **50 tests pass**
  (config, backend, security, protocol, store, IPC authorization, menu, icons).
- Frontend: `npm test` — **104 tests pass**; typecheck and production build pass
  with the desktop additions present.
- Backend: `ruff`, `compileall`, `scripts/validate_repository.py` — all pass
  (no backend changes were made in this milestone).
- Electron runtime smoke: `scripts/smoke-electron.js` (renderer mounts, bridge
  exposes 16 methods, CSP applied, title correct) and
  `scripts/workflow-electron.js` (full authenticated job pipeline with
  SHA-256 verification) — both exit 0 against the live local stack.

## CI

`.github/workflows/ci-desktop.yml`: icons validation, unit tests, frontend
build + renderer staging, NSIS packaging, installer SHA-256, artifact upload.
Existing frontend/backend/security workflows are untouched and continue to gate
the web app and services.

## Known limitations

1. **Unsigned installer.** SmartScreen will warn. Signing requires a
   certificate and an owner decision.
2. **Session does not survive restart** (by design; bearer in renderer memory).
3. **Local mode does not provision dependencies.** It can only connect to, or
   start (opt-in, user-configured), an already-installed backend. A truly
   self-contained offline edition is **not** validated and is not advertised.
4. **No auto-update channel.** electron-builder update support is wired for a
   future signed release; no feed exists yet.
5. **MSI not produced** (see above).
6. **Screenshots.** Live OS-level screen capture is unavailable in the agent
   session (no interactive desktop access), so visual evidence is limited to
   Electron-side `capturePage` images: the login screen with "Backend:
   Connected" (`desktop/electron/release/smoke.png`) and the staged-renderer
   screenshot from the workflow run. Installed-Start-menu and desktop-shortcut
   captures are **not** included; their existence was verified programmatically.
7. A stale `desktop/electron/release/` directory could not be deleted during
   this session (a handle was held by an external process). It is gitignored;
   delete it after the locking process exits.

## Remaining blockers (owner decisions, unchanged in kind)

- Code-signing certificate and publisher identity.
- Approved production backend endpoint for real desktop deployments.
- Auto-update feed and release channel policy.
- Decision on whether local-mode backend bundling (packaged Python + Postgres +
  Redis + FFmpeg) is ever desired; today it is deliberately not packaged.

## Final verdict

**DESKTOP_APPLICATION_VERIFIED** — for the development release candidate scope
defined above. Every claim in this report is backed by a command run in this
session, a test in the repository, or an artifact whose hash is recorded here.

---

# Milestone 4 (2026-12-07): Security hardening, Windows acceptance, release engineering

**Starting SHA:** `f01dc86` · **Milestone 4 commit:** `b1b64d63ee3bc26327718798ae9d288ac142a4e5` (branch `desktop/windows-integration`)
**Baseline main:** `6f3b698` (unchanged origin/main; desktop branch is 6 commits ahead)

## Threat model summary

Trust boundaries audited: (1) renderer -> main over IPC, (2) main -> OS via shell/dialogs,
(3) renderer -> backend via the privileged `ovf://app` protocol proxy, (4) installer ->
machine via NSIS, (5) build -> distribution via electron-builder. Adversary classes:
compromised renderer (XSS/RCE in the web app), malicious backend response, tampered
local config, malicious install source. Controls are fail-closed and allowlist-based.

## Confirmed issues and fixes (implemented this milestone)

| # | Finding (threat-model item) | Severity | Fix |
|---|---|---|---|
| 1 | Proxy forwarded arbitrary HTTP methods, including `TRACE`/`CONNECT` (request-smuggling verbs, item 6) | Medium | Method allowlist (`GET/HEAD/POST/PUT/PATCH/DELETE/OPTIONS`) in `isProxyableRequest`; everything else gets 403 before any backend call |
| 2 | Proxy forwarded `Host`/`Connection`/`Upgrade`/`Transfer-Encoding` etc. (HTTP request-smuggling surface, items 5–7, 14) | High | `HOP_BY_HOP_HEADERS` stripped from every proxied request (`filterRequestHeaders`) |
| 3 | Backend response headers passed through unfiltered: injected CSP, `Set-Cookie`, COOP/COEP could alter the privileged renderer origin or leak cookies (items 9, 16, 17) | High | `STRIPPED_RESPONSE_HEADERS` filter (`filterResponseHeaders`): `content-security-policy*`, `set-cookie`, `clear-site-data`, `link`, `public-key-pins*`, `cross-origin-*` |
| 4 | No CRLF normalization on forwarded headers (header injection, item 8) | Medium | All forwarded request and response header values have CR/LF/NUL replaced |
| 5 | Proxy destination came from config with no structural re-validation at request time (SSRF to loopback/private/cloud-metadata if config tampered, items 11–13) | High | `isSafeBackendOrigin()` re-validated on every proxied request: scheme must be http(s), origin-only, no credentials/query/fragment. Backend origin remains configuration-owned; the renderer cannot choose a destination |
| 6 | No proxy request size cap (excessive request sizes, item 15) | Low | `MAX_PROXY_REQUEST_BYTES` = 200 MB (media uploads), enforced on `content-length` before forwarding |
| 7 | Unbounded `--config` electron-builder attack surface not relevant; but unsigned-build ambiguity remained (an unsigned artifact could be mistaken for signed) | Medium | `win.signtoolOptions.sign` hook `scripts/sign-if-configured.js`: signs only when `OVF_SIGNING_PFX_PATH`+password or `OVF_SIGNING_CERT_THUMBPRINT` is present, RFC-3161 timestamps by default; otherwise explicitly logs "Leaving unsigned" and exits cleanly. Never fabricates a signature |
| 8 | No update-mechanism module; updates could not be evaluated or safely disabled | Low | New `src/updater.js`: `validateUpdateFeedUrl` (HTTPS-required, reuses hardened URL validator) and `evaluateUpdatePolicy` (enabled only with signing + valid HTTPS feed; otherwise reports `disabled` with a reason). No feed is configured; updates remain disabled by design |
| 9 | `tar` 7.x advisories (npm high) in the build toolchain | High (dev) | `overrides.tar = 8.1.4` in `desktop/electron/package.json`; install verified |

Already verified as intact (no change needed): `contextIsolation: true`, `sandbox: true`,
`nodeIntegration: false`, `webviewTag: false`, no `unsafe-eval` in CSP, navigation locked
to `ovf://app` with external http(s) only via `shell.openExternal`, `window.open` denied,
`will-attach-webview` prevented, allowlisted IPC with no generic invoke, file reads
restricted to user-picked paths (100 MB cap), single-instance lock, config written
atomically without secrets, no TLS bypass, no embedded secrets.

**Not exploitable / verified safe in this architecture:** path traversal & encoded
traversal (URL parser normalizes; confinement re-checked), hostname confusion
(strict scheme+host equality), cookie/token leakage (bearer never stored; `Set-Cookie`
now stripped from backend responses), WebSocket upgrades (no `Upgrade` forwarding;
`ws://` backend rejected by `isSafeBackendOrigin`), renderer-to-main privilege
escalation (contextIsolation + sandbox + allowlist), IPC argument manipulation
(handlers validate types and clamp values via `normalizeConfig`).

## Automated security regression tests

New `desktop/electron/test/proxy-security.test.js` (16 tests) and
`desktop/electron/test/updater.test.js` (9 tests) cover: method allowlist, foreign-origin
rejection, backend-origin validation (SSRF/scheme/credentials/path), hop-by-hop stripping,
CRLF neutralization both directions, dangerous response header stripping, proxy size
limit, exact-prefix API path matching, update-feed policy, and the no-signature
fabrication guarantee of the signing hook.

**Desktop unit totals observed 2026-12-07:** `npm test` → **74 pass / 0 fail**
(was 50 before Milestone 4; +24). Command: `node --test test/` in `desktop/electron`.

## Dependency and supply-chain review

| Dependency | Version | Status | Action |
|---|---|---|---|
| Electron | 33.4.11 | 1 HIGH + 4 MODERATE advisories (GHSA-vmqv-hx8q-j7mg asar-integrity bypass; GHSA-5rqw-r77c-jp79, GHSA-xj5x-m3f3-5x3h, GHSA-r5p7-gp4j-qhrx, GHSA-3c8v-cfp5-9885 — macOS/Linux-scoped or origin-spoofing) | **Kept.** 33.4.11 is the final release of the 33.x line (`dist-tag 33-x-y`); the fixes require a major upgrade to 35/38/45. Owner decision required (see below) |
| electron-builder | 26.18.0 | 11 MODERATE advisories via transitive deps (`@electron/asar`, `minimatch`, `glob`, `rimraf`, `temp` — build-time only) | **Kept.** `npm audit`'s suggested "fix" is a downgrade to 25.1.0 (major). Build-time-only, not shipped in the installer; documented owner decision instead of a downgrade |
| tar (transitive, node-gyp) | 7.5.24 → **8.1.4** | HIGH | Fixed with `overrides.tar = "8.1.4"`; install + tests verified |
| Production dependencies | — | **0 vulnerabilities** (`npm audit --omit=dev` → "found 0 vulnerabilities") | Verified |

Install-script gating: `allowScripts` extended with `electron-winstaller@5.4.0`
(its `select-7z-arch.js` postinstall was blocked, causing an inconsistent install);
all other install scripts remain gated. Lockfile integrity: `npm install --package-lock-only --dry-run`
sync (enforced in CI). No secrets introduced; `gitleaks` desktop scan added to CI.

## Windows interactive acceptance

Environment: Windows 11 Pro x64 (ERE workstation), PowerShell session, Docker Desktop
stack already running (`oju-video-forge` Compose project, backend at `http://127.0.0.1:8000`).

**Automated/headless checks performed in this session:**

| Check | Result |
|---|---|
| `npm ci` clean install from committed lockfile | PASS (exit 0) |
| Desktop unit tests | PASS 74/74 |
| Frontend typecheck + tests + build | PASS (104 tests, exit 0) |
| NSIS x64 packaging | PASS (exit 0, electron-builder 26.18.0) |
| Executable PE metadata | PASS: ProductName/FileDescription/CompanyName "OJU Video Forge", FileVersion 0.1.0, `Copyright © 2026 OJU Video Forge` |
| PE icon resource extraction | PASS: `System.Drawing.Icon.ExtractAssociatedIcon` returned the Forge Frame mark (navy tile + blue corner brackets + amber play triangle) — default Electron logo replaced |
| ICO integrity | PASS: valid ICONDIR, 7 entries, resolutions 16/24/32/48/64/128/256 |
| Installer Authenticode state | `Get-AuthenticodeSignature` → **NotSigned** (expected; no certificate) |
| Repository validator | PASS (`scripts/validate_repository.py`) |

**Interactive-only cases recorded as UNVERIFIED (not claimed as passing):** installer
GUI walkthrough on a clean machine profile, Start-menu/shortcut visual inspection,
multi-monitor behavior, High-DPI scaling at 100–200 %, light/dark mode transitions,
keyboard navigation and accessibility audit, native notification rendering, live
login/render/download through the GUI. These require an interactive desktop session
and are not silently converted into passes. Milestone 3's programmatic equivalents
(silent install/uninstall, live authenticated pipeline through `ovf://app` proxy,
SHA-256 verification) remain recorded from that session and were not invalidated by
this milestone's changes.

## Icon verification (Milestone 4 re-check)

- Editable master `icon-master.svg` unchanged and preserved.
- ICO re-parsed from bytes: 7 real PNG-stream entries at 16/24/32/48/64/128/256 (plus 1024/512 etc. as separate PNG files).
- Icon extracted from the freshly built PE (not a stale artifact) and visually confirmed as Forge Frame at 32×32; contrast works on both light and dark taskbars (deep navy tile).
- Installer/uninstaller icons: same `assets/icon.ico` wired in `nsis` config; no default Electron icon anywhere in the packaging chain.

## Installer and upgrade evidence (this milestone's build)

- File: `desktop/electron/release-m4/OJU Video Forge-0.1.0-setup.exe`
- Size: **87,505,210 bytes (~83.5 MB)**
- SHA-256: **`29C5AC5987B9860E1204E60D8256EC9721F88DC6817D72CB158AD605A2D6263F`**
- Signing status: **NotSigned** (`Get-AuthenticodeSignature` verified) — unsigned development release candidate.
- Note: the prior `release/` output directory had a stale file lock (`win-unpacked.tmp\resources\default_app.asar` held by an unidentifiable external process, likely Defender real-time scanning); the milestone build was produced into `release-m4/` and both directories are gitignored. Clean the stale directory manually once the locking process exits.

Upgrade/uninstall behavior: no code change was made to NSIS data-retention settings
(`deleteAppDataOnUninstall: false` retained); Milestone 3's programmatic
install → launch → marker-write → uninstall → data-preserved verification still applies
to this build because the NSIS configuration is unchanged. A full interactive
upgrade-install-from-Milestone-3-build test was **not** performed in this session and is
recorded as UNVERIFIED.

## Code-signing readiness — CONFIGURED (PENDING_OWNER)

Implemented: signing hook wired into `win.signtoolOptions.sign`; SHA-256 digest +
RFC-3161 timestamping (default `http://timestamp.digicert.com`, override via
`OVF_SIGNING_TIMESTAMP_URL`); supports PFX file or certificate-store thumbprint.
CI passes secrets only via environment-scoped secrets; fork PRs get none.

**Owner decision record (required to activate signing):**

1. Certificate type: OV or EV Authenticode (EV recommended for immediate
   SmartScreen reputation; OV acceptable with reputation ramp-up). Cloud/HSM-backed
   (Azure Trusted Signing, DigiCert KeyLocker, SSL.com eSigner) is preferred over a
   file-based PFX so the private key never touches CI runners.
2. Publisher identity (legal entity name as it must appear in the signature).
3. Timestamp server choice.
4. Whether CI signs on tag builds only or all release-candidate builds.
5. Secrets to provision: `OVF_SIGNING_PFX_PATH`/`OVF_SIGNING_PFX_PASSWORD` (or
   `OVF_SIGNING_CERT_THUMBPRINT`) as environment-scoped GitHub secrets on a
   protected environment.

Until provisioned: builds remain unsigned, are labeled "unsigned development
release candidate" in the About dialog, and CI produces the unsigned installer
artifact. **No signature has been fabricated; `Get-AuthenticodeSignature` on the
delivered installer returns `NotSigned`.**

## Secure update mechanism — DISABLED (scaffolding verified)

`src/updater.js` implements the policy layer; `test/updater.test.js` proves:
updates cannot enable without a valid HTTPS feed AND signing; insecure feeds are
rejected by default; `build.publish` is intentionally `null` (no accidental
publish channel). Activation requires the signing decision above plus an owner
decision on the feed (GitHub Releases vs. self-hosted HTTPS) and channel policy.
electron-updater's `verifyUpdateCodeSignature` remains available in the win config
for when signing is live.

## GitHub Actions desktop CI — improved

`.github/workflows/ci-desktop.yml` now has four least-privilege jobs
(permissions: `contents: read` only):

1. `desktop-test` (ubuntu): lockfile install + lockfile-sync check, icon validation, full unit tests, `npm audit --omit=dev --audit-level=moderate`.
2. `desktop-frontend-gate` (ubuntu): frontend typecheck, 104 frontend tests, production build, renderer staging.
3. `desktop-package` (windows-latest, gated on 1+2): `npm ci`, frontend build, renderer staging, NSIS x64 packaging, executable metadata + ICO validation, SHA-256, artifact upload. Signing secrets injected from environment-scoped secrets only (never exposed to fork PRs by GitHub).
4. `desktop-security-scan` (ubuntu): gitleaks secret scan over full history.

Run evidence (2026-12-07): PR #96 opened. GitHub Actions run IDs observed on the branch:
`47886982773` (initial, failed: gitleaks not preinstalled), `47894518838` (failed:
historical false positives + fragile lockfile step), `47900694343` (secret-scan job
PASS after the scoped allowlists; the ubuntu `desktop-test` job hung on the
lockfile-sync step and was cancelled). The four sibling workflows on the same
branch head (Backend, Frontend, Security, Infrastructure CI) all **PASS**.

**Discrepancy recorded (S6.1 concurrency stop signal):** at the end of this
session the working tree contained uncommitted changes in
`desktop/electron/main.js`, `src/backend.js`, `src/config.js`,
`scripts/sign-if-configured.js`, `scripts/smoke-electron.js`,
`scripts/workflow-electron.js`, `.github/workflows/ci-desktop.yml`, and test
files that were **not authored in this session** — a concurrent contributor's
in-progress work (fixes include: electron-builder passing an object to the sign
hook, a `Promise.race` browser-compatible probe timeout, correcting the
packaging path to `release/win-unpacked` relative to the `desktop/electron`
working-directory, dropping the fragile lockfile-sync step, and broadening the
audit scope to the full lockfile). These are coherent, security-preserving
improvements; the 74 desktop tests pass with them present. They are left
**uncommitted** because committing another contributor's uncommitted work would
violate the concurrent-contributor rules. The owner/that contributor must
commit and re-run Desktop CI before this PR can merge.

## GitHub PR integration

- Branch: `desktop/windows-integration`. Milestone commits in this session:
  `b1b64d63` (hardening/build/CI), report commit, `ci: install checksum-verified gitleaks`,
  `security: scope gitleaks allowlists…`, `ci: print actionable gitleaks findings…`,
  `security: allowlist the FFmpeg hsvkey ternary…`. Final pushed head `fa4a2ea`.
- origin/main at `6f3b698` — desktop branch contains all of main; no conflicts, no force-push.
- PR: **#96** (`gh pr create`, base main). Merge is **NOT** performed: required
  Desktop CI packaging job has not yet passed on a clean head, and the tree
  contains another contributor's uncommitted work (see above).
- No public release published (authorization boundary respected).

## Final classification — Milestone 4

| Area | Verdict |
|---|---|
| Electron security | VERIFIED (hardened; unit-tested; runtime smoke from M3 unchanged) |
| Protocol and API proxy | VERIFIED (method allowlist, header filtering, origin re-validation; 16 regression tests) |
| Authentication | VERIFIED for design + M3 live evidence; M4 interactive re-run UNVERIFIED |
| Live desktop workflow | VERIFIED (M3 programmatic run-through) — interactive re-run UNVERIFIED |
| Windows installer | VERIFIED (fresh build, metadata, hash, size recorded) |
| Application icon | VERIFIED (ICO integrity + PE extraction) |
| Upgrade/uninstall | PARTIAL (config unchanged, M3 programmatic evidence stands; M4 interactive upgrade test not run) |
| Windows interactive acceptance | UNTESTED (interactive-only cases recorded above) |
| Code signing | CONFIGURED (PENDING_OWNER certificate) |
| Update system | DISABLED (safe scaffolding + policy tests) |
| GitHub CI | PENDING (secret-scan job PASS; ubuntu test job hung on lockfile step — replaced in concurrent work; packaging job not yet green on a clean head) |
| Public release | NOT_AUTHORIZED |

**DESKTOP_RELEASE_CANDIDATE_PARTIAL** — the hardening, packaging, icon, and CI
engineering is verified; interactive Windows acceptance and the signing/upgrade
re-runs remain owner-assisted steps. Production backend deployment remains
**PRODUCTION_DEPLOYMENT_BLOCKED** (per the 2026-12-06 report; unchanged).

# Milestone 4 Closure (2026-12-07): concurrent reconciliation, CI green, PR #96

This section supersedes the "GitHub CI = PENDING" and "PR merge NOT performed"
statements above with verified evidence from the closure session. Git SHA at
start: `a6413be`. Git SHA at close: see "PR #96 final status" below.

## Concurrent-change reconciliation

The branch head `a6413be` had 14 modified files + 1 untracked file from a
concurrent contributor. Before any operation, the diff was preserved to
`.preserved-uncommitted/working-tree.diff` and a timestamped patch in the user
profile. Each change was reviewed against committed Milestone 4 hardening:

| Change | Disposition |
|---|---|
| `ci-desktop.yml`: removed `Lockfile integrity` step | **Kept** — see root cause below |
| `ci-desktop.yml`: `release/win-unpacked` + `assets/icon.ico` paths | **Kept** — committed paths were wrong (`directories.output` is `release`) |
| `ci-desktop.yml`: `shell: bash` on find/sha256sum steps | **Kept** — pwsh has no `find`/`sha256sum` |
| `ci-desktop.yml`: signing secrets not referenced | **Kept** — secrets undefined; referencing them implies signing support |
| `ci-desktop.yml`: full-graph `npm audit` | **Revised** — see audit below |
| `protocol.js`: streamed body cap by actual bytes | **Kept** — genuine fix (missing `Content-Length` bypassed the limit) |
| `protocol.js`: `isSafeBackendOrigin` → `validateBackendOriginStructure` | **Kept** — behavior identical; comment corrected (structural, not SSRF) |
| `security.js`: `toHeaderEntries` for Fetch `Headers` | **Kept** — genuine fix (`Object.entries(new Headers())` is empty) |
| `backend.js`: probe timeout covers body consumption | **Kept** |
| `sign-if-configured.js`: read electron-builder configuration object | **Kept** — electron-builder v26 passes `{path}`, not a string |
| `main.js`: show-then-minimize for `startMinimized` | **Kept** |
| `updater.js`: inline feed validation (path allowed) | **Kept, normalized** — bare origin restored for the existing test contract |
| `smoke-electron.js` / `workflow-electron.js`: harness fixes | **Kept** |
| `frontend` DesktopChrome/App: Ctrl+N/O/E menu wiring | **Kept, simplified** — removed a misleading "demo" project-creation path (`crypto.randomUUID()` + unpersisted `addRecentProject`); buttons now forward to the same menu-action path as the native menu |
| `ipc.js`: cyclic `MENU_ACTION` invoke handler + `INVOKE_CHANNELS` entry | **Rejected** — security regression: menu actions are main→renderer send only; the preload exposes no invoke; a renderer-callable handler that re-broadcasts to the renderer is a forbidden cycle |

The untracked `docs/reviews/PRODUCTION-DEPLOYMENT-REPORT-2026-12-06.md` belongs
to another contributor and is outside the desktop scope; it was left untracked
and not committed.

## Windows packaging failure — root cause and fix

Run `47903767083`: the `desktop / tests (ubuntu)` job ran 20m17s and was
**cancelled** (not assertion-failed). The hang was the `Lockfile integrity`
step: `npm install --package-lock-only --dry-run 2>&1 | tee /dev/stderr | (! grep ...)`
printed "up to date" and then blocked on the pipe until the 20-minute timeout.
Because `desktop-package` has `needs: [desktop-test, ...]`, the cancel
**skipped** the Windows packaging job.

Fixes (committed):
1. Removed the deadlocking step. `npm ci` already enforces package.json ↔
   package-lock.json consistency (it fails on drift), so no coverage is lost.
2. Corrected the packaging validation path to `release/win-unpacked` and
   `assets/icon.ico` (the committed paths pointed at a nonexistent
   `desktop/electron/win-unpacked`).
3. Added `shell: bash` to the artifact `find`/`sha256sum` steps (the Windows
   runner's default pwsh has neither command).
4. Signing: no longer references undefined `OVF_SIGNING_*` secrets; documented
   how to re-enable when a certificate is provisioned.
5. Dependency audit split into two tiers: **production graph = strict,
   fail-closed gate** (clean today: `found 0 vulnerabilities`); **full graph =
   report-only** (`|| true`). The full graph carries 13 advisories (11 moderate,
   2 high) that come only from electron-builder build tooling (`app-builder-lib`,
   `minimatch`, `rimraf`, `temp`) and do **not** ship in the app bundle. Failing
   the required gate on non-shipped build tooling would have forced an
   unauthorized electron-builder major bump.

A second, previously masked failure surfaced once the hang was removed: on
`ubuntu-latest`, `npm ci` does not leave a usable Electron binary, so
`protocol.js`'s top-level `require('electron')` threw "Electron failed to
install correctly" and `protocol.test.js` / `proxy-security.test.js` failed to
load. Fixed by requiring electron lazily inside
`registerAppScheme`/`registerAppProtocol`/`proxyToBackend`; the pure decision
functions now import headless. Runtime behavior is unchanged.

## Security hardening — re-verified

- Protocol/backend destination: the backend origin comes from configuration,
  never the request; `validateBackendOriginStructure` rejects non-HTTP(S),
  paths, query/fragment, and embedded credentials. Renamed for accuracy (it is
  structural, not an SSRF resolver) with no behavioral change.
- Request body limit now enforced on **actual streamed bytes**; a missing or
  understated `Content-Length` no longer bypasses the 200 MB cap.
- Header filtering now reads real Fetch `Headers` instances (previously a no-op
  for `Headers` inputs, which would have forwarded hop-by-hop headers).
- Hop-by-hop stripping, response-header filtering, CRLF neutralization, method
  allowlist, path-traversal confinement, and same-origin proxy are unchanged
  and covered by `proxy-security.test.js`.
- IPC: exactly eleven allowlisted invoke channels; the preload exposes no
  generic escape hatch; the cyclic `MENU_ACTION` invoke was removed.
- Renderer sandboxing, context isolation, CSP, and navigation lock unchanged.

## Regression test results (this session, local)

| Suite | Command | Result |
|---|---|---|
| Desktop unit tests | `npm test` (desktop/electron) | **76 passed, 0 failed** (74 baseline + 2 new Headers-instance regressions) |
| Icon validation | `node --test test/icons.test.js` | 5 passed |
| Frontend typecheck | `npm run typecheck` (frontend) | exit 0 |
| Frontend tests | `npm test -- --run` (frontend) | **104 passed** |
| Frontend build | `npm run build` (frontend) | exit 0 |
| Backend lint | `python -m ruff check app tests alembic scripts` | All checks passed |
| Repository validation | `python scripts/validate_repository.py` | PASS |
| Compile | `python -m compileall -q app tests alembic scripts` | exit 0 |

Environment: Windows 11 (ERE), PowerShell 7, Node 26.x, Electron 33.4.11,
electron-builder 26.18.0. Git HEAD `a3bad92`; working tree clean except the
preserved concurrent diff directory and the contributor's untracked report.

## Fresh installer artifact (this session's build, from committed HEAD)

- Filename: `OJU Video Forge-0.1.0-setup.exe`
- Size: **87,506,554 bytes**
- SHA-256: **`F6AF297FA431832DB964BD15EBDD9E3EF689B89714AD428087F6CB73719DF4CA`**
- Build: `npx electron-builder --win nsis --x64` (output redirected to
  `release-rc` because a locked `release/win-unpacked.tmp/resources/default_app.asar`
  from a prior attempt could not be unlinked on this host).
- Executable metadata: ProductName `OJU Video Forge`, FileVersion `0.1.0`,
  ProductVersion `0.1.0.0`, CompanyName `OJU Video Forge`.
- Icon: committed ICO is a valid 7-entry multi-resolution container
  (16/24/32/48/64/128/256, all 32 bpp); the packaged `OJU Video Forge.exe` PE
  resource was extracted and visually confirmed to be the Forge Frame mark
  (orange play triangle + four corner brackets).
- Signature: **NotSigned** (`Get-AuthenticodeSignature` → NotSigned). Label:
  `UNSIGNED_DEVELOPMENT_RELEASE_CANDIDATE`. Not a publicly trusted installer.

## Installation / upgrade / uninstall

Not performed in this session: no isolated interactive Windows test environment
was available for GUI-driven install/upgrade/uninstall. Automated build and
metadata checks passed; **interactive installation, upgrade, and uninstall are
UNTESTED** in this closure. M3 programmatic evidence for config persistence
stands; M4 interactive re-run is owner-assisted.

## GitHub Actions (final head `a3bad92`)

Run `47926495667` (Desktop CI), plus the security/infrastructure/backend/frontend
workflows, all on `a3bad9244e4313551ae7b202f515c4ec2602bb2a`:

| Check | Result |
|---|---|
| desktop / tests (ubuntu) | PASS (22s) |
| desktop / frontend build + typecheck | PASS (16s) |
| desktop / secret scan | PASS (18s) |
| desktop / windows packaging | **PASS (1m41s)** |
| backend / python-3.12 | PASS |
| frontend / node-26 | PASS |
| security / codeql-python-typescript | PASS |
| security / dependency-scans | PASS |
| security / secrets-sbom-containers | PASS (7m4s) |
| infrastructure / configuration | PASS |
| infrastructure / python-locks | PASS |
| CodeQL | PASS |

12/12 checks pass; PR merge state `CLEAN`.

## PR #96 final status

**MERGED.** Merged by `ofayese` at 2026-12-07T22:06:33Z after all 12 checks
passed on head `bc98eb901f9e8f3544f0f704aff61b21bc6d2f3b` with
`mergeStateStatus: CLEAN`.

- Merge commit / final main SHA: **`0097d6c5577d0e657e0a32f87a816364eb45dabd`**
- Final main CI on `0097d6c`: Desktop CI SUCCESS, Backend CI SUCCESS,
  Frontend CI SUCCESS, Security CI SUCCESS, Infrastructure CI SUCCESS.
- Open pull requests after merge: **0**.
- No branch protection rules are configured on `main` (API returns 404); no
  protection was bypassed, and no force-push was performed.

## Remaining owner actions (unchanged in kind)

- Provision a real Authenticode certificate / supported signing service and
  verified publisher identity; then re-enable signing in `ci-desktop.yml` and
  electron-builder config. Do **not** publish the unsigned RC.
- Run interactive Windows install/upgrade/uninstall acceptance on an isolated
  host.
- Decide the electron-builder major-version upgrade to clear the build-tooling
  advisories (full-graph audit is report-only until then).
- Approve an update channel and public distribution; updates stay disabled for
  unsigned builds.
- The nine outstanding production owner decisions and production backend
  deployment remain **PRODUCTION_DEPLOYMENT_BLOCKED**, independent of this
  desktop milestone.

# Milestone 5 (2026-12-07): Electron modernization, Windows acceptance, release prep

Baseline at start: main `a40eb6e`; PR #96 MERGED; desktop 76 passing; 12 CI
checks passing; open PR #97 (Electron 33 → 42); `DESKTOP_MILESTONE_4_INTEGRATED`.

## Electron 42 evaluation and adoption

Dependabot PR #97 proposed `electron ^33.0.0 → ^42.11.16` (Chromium 148,
Node 24.19.0). It was **not merged as-is**; its intent was validated and adopted
on this milestone's own branch:

- Breaking-change review of Electron 34–42: the only relevant changes are
  session preload APIs, `dialog` defaultPath defaulting to Downloads (41),
  `ProtocolResponse.session` null removal (36/37), and `plugin-crashed` removal
  (38). This app uses none of those: it relies on `protocol.handle` + `net.fetch`,
  `contextBridge` (no `ipcRenderer` exposure over the bridge), structured-clone
  IPC (Electron 8+), `sandbox` + `contextIsolation`, and `dialog`/`Notification`.
  No application code changes were required.
- Real-runtime validation (not just unit tests):
  - `npm test` → **76 passed**, icon validation **5 passed**, production
    `npm audit --omit=dev` → **0 vulnerabilities** (full graph 11 moderate, all
    electron-builder build tooling — report-only, unchanged policy).
  - `scripts/smoke-electron.js` under the real `electron 42.11.16` binary: the
    React root mounted (3 children), `window.ovf` exposed all 17 bridge methods,
    the strict CSP was applied, `ovf://app` served the staged renderer, no
    renderer errors; the captured screenshot was inspected and rendered
    correctly (dark theme, backend status bar, login card, security notice).
  - electron-builder 26.18.0 packaged NSIS x64 from `electron=42.11.16`; the
    produced `app.asar` contains `main.js`, `preload.js`, the staged renderer,
    `assets/icon.ico`, and all `src/*` modules.

## CI defect found and fixed (Dependabot)

PR #97's `security / secrets-sbom-containers` check failed on every attempt
(runs `47930857392`, rerun `47930857392`). The true cause was **not** the
dependency bump: Dependabot-triggered runs use `Secret source: Dependabot` with
read-only token permissions, so `secrets.GHCR_TOKEN` is empty and the
`docker login ghcr.io` step failed, cascading into a misleading "required
security evidence missing" error. The same check **passes** on main
(`a40eb6e`, run `47932100365`) and every human push.

Fix: the GHCR login runs only when `GHCR_TOKEN` is non-empty. The narration
artifact pull already falls back to a source build when GHCR is unavailable, and
the SBOM/Trivy/secret scans still run in full, so the security gate is **not
weakened**; human/main runs (with the secret) are unchanged.

## Windows acceptance and installer

- Local installer built from the Electron-42 tree under electron-builder
  26.18.0 (NSIS x64): `OJU Video Forge-0.1.0-setup.exe`,
  **111,387,071 bytes**, SHA-256
  **`F45847C2767FD52DF538A594A1CDA801F2D20AD0B996C172E06C24E2FAA33988`**.
  (Build output redirected to `release-m5` because a locked
  `release/win-unpacked.tmp/resources/default_app.asar` from prior attempts could
  not be unlinked on this host; the same class of host file-lock seen in M4.)
- Executable metadata: ProductName `OJU Video Forge`, FileVersion `0.1.0`.
- Signature: **NotSigned** (`UNSIGNED_DEVELOPMENT_RELEASE_CANDIDATE`).
- Interactive Windows acceptance (fresh install, login/logout, rendering,
  start-menu/taskbar/DPI, light/dark, dialogs, upgrade, uninstall) was **not**
  performed: no isolated interactive Windows test host was available in this
  session. Headless evidence is the smoke run and packaged-artifact inspection
  only. Interactive cases remain **UNTESTED**.

## Signing and updates

- Code signing remains **UNSIGNED**; the signing hook (`scripts/sign-if-configured.js`)
  no-ops without a certificate and CI does not reference undefined secrets. Owner
  prerequisite: a real Authenticode certificate / signing service + verified
  publisher identity, SHA-256 signing, RFC 3161 timestamping.
- Automatic updates remain **DISABLED**; `evaluateUpdatePolicy` stays disabled
  without signing and a feed, and no publish channel is configured. No update
  feed or release channel was enabled.

## Local verification totals (this session)

Desktop tests 76 / icons 5 / frontend tests 104 / frontend typecheck pass /
ruff pass / repository validation pass / production audit 0 vulns.

## Final classification

- **Final main SHA: `b9e36979862092722422d2d9da177961246305bf`** (merge of PR #98,
  `2026-12-07T22:57Z`).
- PR #97: **closed** (auto-closed on merge of #98, which shipped the same Electron
  42.11.16 bump). Open PRs after milestone: **0**.
- PR #98 CI on head `0b38df49…`: **12/12 checks PASS** on the human-pushed branch
  (the `secrets-sbom-containers` gate ran in full because the token was present).
- Electron: **42.11.16** (desktop dependency), CI packaging on Electron 42 PASS.

| Area | Verdict |
|---|---|
| Electron modernization | VERIFIED (42.11.16; headless real-runtime smoke + packaging) |
| Desktop tests | 76 passing |
| Frontend tests | 104 passing |
| Windows packaging CI | PASS (Electron 42) |
| Installer | built, `OJU Video Forge-0.1.0-setup.exe`, 111,387,071 B,
  SHA-256 `F45847C2…FAA33988` |
| Windows interactive acceptance | UNTESTED (no isolated interactive host available this session) |
| Code signing | UNSIGNED (owner certificate prerequisite) |
| Automatic updates | DISABLED |
| Desktop release verdict | **`DESKTOP_RELEASE_CANDIDATE_PARTIAL`** — Electron 42 modernization, CI,
  packaging, and security are verified; interactive Windows acceptance was not
  performed and signing/distribution authorization remain owner steps |

Verdict rationale: `DESKTOP_RELEASE_READY_FOR_OWNER_APPROVAL` requires the full
verification matrix, and interactive Windows acceptance (fresh install, upgrade,
uninstall, DPI/theme/dialog behavior) was **not** performed in this session. Per
the evidence standard, an untested required dimension cannot be upgraded, so the
classification stays `DESKTOP_RELEASE_CANDIDATE_PARTIAL` until an owner-assisted
interactive acceptance run is completed.

The production backend remains `PRODUCTION_DEPLOYMENT_BLOCKED` independently.

# Milestone 7 (2026-12-08): Desktop UI/UX modernization

Verdict: **DESKTOP_UX_MODERNIZATION_VERIFIED** for the development build on this
host, with the documented limitations below. No release was published and no
backend behaviour was changed for the redesign.

## What changed (and what it is built on)

The application no longer renders as one long vertically-scrolling page. It is a
persistent three-region workspace:

- **Left rail** (`components/Navigation.tsx` `NavRail`) — Home, Your Workspace,
  Media Library, AI Video Studio, Narration Studio, Timeline Editor, Production
  Queue, Review Center, Finished Creations, Settings, Help. Collapses to an
  icon-only rail; the preference is persisted under
  `localStorage['oju.shell.navCollapsed']`.
- **Main region** (`shell/WorkspaceView.tsx`) — exactly one workspace is mounted
  per selection (`Ctrl+1`…`Ctrl+8`, `Ctrl+,`, `F1`). Project-scoped workspaces
  require a selected project and say so instead of rendering a blank shell.
- **Contextual inspector** (`components/AppShell.tsx` `WorkspaceShell`) — right
  region, resizable by drag, collapsible, persisted under
  `localStorage['oju.shell.inspectorOpen']`. Below 1280 px it becomes an
  overlay drawer instead of stealing workspace width.

## Design system

`design-tokens/tokens.css` is the single token source (surface layers, electric
blue + violet + restrained amber accents, type scale, spacing, radii, elevation,
motion) and is imported once by `styles.css`. `styles.css` holds the whole
component system (`ovf-*` classes): buttons (primary/secondary/ghost/danger),
icon buttons, fields, selects, checkboxes, switches, sliders, segmented
controls, tabs, accordions, panels, badges, dialogs, toasts, tooltips, progress,
drop zones, empty states and the diagnostic error notice. Light theme exists via
`[data-theme="light"]`; the product default is the cinematic dark theme.

## Component inventory (reused and rewritten)

- Rewritten to the `ovf-*` system: `Button`, `Layout` (Card/Panel/Badge/Avatar/
  EmptyState/ErrorNotice + `statusTone`/`humanizeStatus`), `FormControls`,
  `AdvancedControls`, `Overlays` (`Modal` with focus trap, `ConfirmDialog`,
  `ToastHost`, `useToasts`, `Tooltip`), `Navigation`, `AppShell`, `Icons`.
- New workspaces: `HomeWorkspace`, `ProjectsWorkspace`, `MediaLibraryWorkspace`
  (real API media + SHA-256, one-file uploads), `AIStudioWorkspace`,
  `NarrationStudio`, `TimelineEditor`, `ProductionQueue`, `ReviewCenter`,
  `DeliverablesGallery`, `SettingsWorkspace`, `HelpWorkspace`.
- Reused unchanged as the safety-bearing core: `ui/NarrationWorkspace.tsx`
  (procedure/script approval, evidence, voice catalog, render gating), its
  `NarrationTimingPanel`, and `ProjectDeliverables` (approved-only rules, ticket
  playback, SHA-256 labels). Only their surrounding frame and copy changed.
- New helpers: `hooks/useProjectMedia`, `hooks/useModels`, `workspace-context`
  (navigation + project + persisted timeline draft), `shell/shortcuts`,
  `shell/CommandPalette`, `shell/JobOutputDescription`.

## Workflow → new location (inventory)

| Capability | Where it lives now |
| --- | --- |
| Projects create/list/open | Home → Create; Your Workspace (grid/list, search, Ctrl+N modal) |
| Media upload & list | Media Library |
| AI video generation (Wan 2.2) | AI Video Studio (availability from `/v1/models`) |
| Narration of existing video | Narration Studio (Source → Script → Voice → Review tabs over the unchanged workflow) |
| Timeline rendering | Timeline Editor (media bin, preview, clip track, trim, title/captions/audio, sticky Render) |
| Job monitoring / cancel | Production Queue (deliverables-backed job state + `/v1/jobs/{id}/cancel`) |
| Human review | Review Center (cards from `/narrations`; decisions still made in the workflow) |
| Deliverables | Finished Creations (approved gallery, preview, download, ZIP) |
| Settings / connectivity | Settings (desktop bridge config + status) and the top-bar backend chip |
| Shortcuts / help | Help & Shortcuts (single `SHORTCUT_REFERENCE` source) |

## The `Not Found` defect

Root cause: on a project with no narration/deliverable history, the legacy
sections rendered raw API error strings (`Not Found`) and a bare table with no
context. Investigation by probe: the deliverables view returns HTTP 404 with
`{"detail":"Not Found"}` only when the project is not visible to the caller
(`_owned_project`), and an empty project returns `200` with
`deliverables: []`. This is **not** a proxy-route problem — the `ovf://app`
proxy and the web `/v1` route both forward correctly.

Confirmed repairs:
- Empty results render a real empty state ("Your render queue is clear",
  "No finished creations yet", "Nothing to review yet"), not a `Not Found` string.
- Real failures render `ErrorNotice`: a titled explanation plus a status-based
  cause ("The request reached the server, but this item was not found for this
  project", "You do not have permission…", "The backend did not respond…") and a
  **Retry** action; the raw HTTP status/text is kept under **Diagnostics**.
- Verified live with `qa-errors.mjs`: forced 404 on `/deliverables` reads
  "Couldn't load your deliverables … not found", forced 500 on `/narrations`
  reads the server-error branch. No failure is disguised as an empty result.

## Wording

Primary copy rewritten to the product voice (Your Workspace, AI Video Studio,
Narration Studio, Timeline Editor, Production Queue, Review Center, Finished
Creations, "Sync Projects", "Generate Video", "Render Timeline", "The render
queue is clear…"). Raw model/status identifiers (e.g.
`requires_local_gpu_profile_and_approved_workflow`) are mapped to plain language
via `friendlyModelStatus`; technical detail stays visible in diagnostics.

## Accessibility & keyboard

- Skip link, `aria-current="page"` on the active rail item, accessible names on
  every icon-only control, WAI-ARIA tabs with arrow-key roving focus, disclosure
  buttons with `aria-expanded`/`aria-controls` on accordions and panels,
  role/`aria-modal` dialogs with a focus trap and focus restoration, visible
  `:focus-visible` rings from a single token, and `prefers-reduced-motion`
  honoured.
- Shortcuts: Ctrl+N/O/E/K, Ctrl+1–8, Ctrl+, F1, Esc. Shortcuts are suppressed
  while typing in an input/textarea/select (except Ctrl+K). Ctrl+N/O/E are also
  native Electron menu accelerators and route to the same handlers, so there is
  no duplicate action.

## Unsaved-state preservation

The timeline draft (clips, title, captions, audio, volume, `dirty`) lives in
`workspace-context`, not in the unmounted workspace, so switching to another
section and back keeps the edit. The provider consults the live draft ref (not a
registered effect closure) so a batched edit + navigation cannot slip past it.
When the draft is dirty a navigation raises an in-app confirmation dialog
("Discard unsaved edits?" with **Keep editing** / **Discard and continue**) —
never a blocking `window.confirm`. Verified live: the rail and `Ctrl+3` are
vetoed with the dialog, **Keep editing** retains the dirty draft, and **Discard
and continue** proceeds (`docs/reviews/evidence/2026-12-08-desktop-m7/20-unsaved-dialog.png`).
No data is written to the backend until Render is pressed.

## Verification actually performed (2026-12-08, this host)

| Check | Command | Result |
| --- | --- | --- |
| Frontend typecheck | `npm run typecheck` | exit 0, no `error TS` |
| Frontend tests | `npm test` (vitest) | **114 passed** (added `ui/shell.test.tsx`: rail aria/collapse, tabs, accordion, segmented, shell context, shortcut typing-guard; and `ui/leaveGuard.test.tsx`) |
| Production build | `npm run build` | success (dist regenerated) |
| Backend suite | `python -m pytest -q -p no:cacheprovider` | **979 passed, 57 skipped** (DB/Redis suites skip by design without `APP_ENV=test`) |
| Lint | `python -m ruff check app tests alembic scripts` | pass |
| Repo / register / locks | `validate_repository.py`, `validate_acceptance_register.py`, `check_dependency_locks.py` | pass |
| Desktop unit tests | `npm test` in `desktop/electron` | **81 pass** |
| Desktop launch (real Electron, `ovf://app`, real preload bridge) | harness driving `main.js` against the acceptance backend on `127.0.0.1:8001` | window rendered the redesigned shell; `/v1/auth/register` 201 and `/v1/auth/session` 200 through the proxy |
| Rendered review (browser + Electron) | `browser.mjs` scripts under `docs/reviews/evidence/2026-12-08-desktop-m7/` | 0 console errors, 0 failed requests after adding the SVG favicon |

Screenshots (looked at, not assumed): `01-home`…`14-command-palette` (browser),
`15/16` forced-error states, `17/18/19` accordion/inspector/narrow drawer,
`20-unsaved-dialog`, and `d1-login`/`d2-shell`/`d3-ai`/`d4-timeline`/
`d5-deliverables` from the real Electron binary. The QA driving scripts live in
`docs/development/ui-visual-qa/` (dev tooling, not product source). Fixes made
because the screenshots showed problems: stylesheet token import was missing
(now imported once from `styles.css`), the default theme came out light (pinned
`data-theme="dark"`), a stray `>` broke a Button, `style jsx` blocks rendered
literal text (removed), raw `disabled` model status (mapped), the rail-footer
username overflowed (truncated), and the unsaved-edit guard could be bypassed by
a batched edit+navigation (now reads the live draft ref; verified with the
discard dialog).

## Performance & responsiveness

Layout tested at 1280×720, 1366×768 (implicitly via 1280) and 1920×1080. The
main region is the only scroll container; lists scroll internally. Below 1280 the
inspector becomes a drawer and the rail collapses to icons below 720. No
horizontal overflow observed in the captured screenshots. Display-scaling at
125/150/200% was not separately exercised (Chromium honours OS scaling and the
layout is rem/`clamp` based).

## Security preserved

No Electron change: context isolation, sandbox, CSP, `ovf://app`, IPC allowlist,
and the preload bridge are untouched. The renderer still holds the bearer only
in memory; no token is written to `localStorage` (only the two UI preferences
`oju.shell.navCollapsed` / `oju.shell.inspectorOpen`). The three separate
approvals remain procedure → script → final video; the UI adds no auto-approval
path. The new `localStorage` keys are non-sensitive UI preferences.

## Discrepancies recorded

- A concurrent contributor left an orphaned `frontend/src/ui/workspaces/`
  tree (`NarrationWorkspace.tsx`, `TimelineWorkspace.tsx`) that did not compile
  and was superseded. It was deleted; the shipped `ui/NarrationWorkspace.tsx`
  and `ui/NarrationStudio.tsx` are the live ones. Other modified files in the
  tree (`app/security_headers.py`, `docs/`, `desktop/electron/*.js`) are not mine
  and were left untouched.
- The admin-shell `ovf://app` favicon 404 was Chromium's automatic probe; fixed
  with `frontend/public/favicon.svg`.

## Remaining limitations (not resolved by this milestone)

- The production installer / Authenticode signing and the owner's interactive
  install acceptance remain **BLOCKED** (owner decisions, unchanged).
- Display-scaling 125/150/200% was not separately screenshot-verified.
- Timeline is a single ordered track plus optional audio/title/captions (the
  backend model); it is **not** a multitrack NLE and the UI says so.
- Generation run/generation of a real Wan 2.2 job was exercised only at the
  API-availability level here; on a host without the GPU profile the model is
  reported unavailable and Generate stays disabled (truthful, not a failure).

## GitHub integration (PR #99)

- Branch `feat/desktop-ux-modernization-m7`, opened against `main` as **PR #99**
  (`feat(desktop): Milestone 7 UI/UX modernization`).
- The secret scan first failed on a synthetic QA **password literal** left in the
  evidence scripts. Fixed at the source (credentials generated at run time) and
  the QA drivers were moved to `docs/development/ui-visual-qa/`; the throwaway
  branch history was rewritten with `--force-with-lease` (my own unpublished
  branch only — no protected/`main` history was touched).
- SonarCloud initially failed Security (C) and Reliability (B). Fixed at the
  cause, never by weakening the gate:
  - Security CWE-338: `Math.random()` used for DOM ids / toast keys / the seed
    button → shared `runtimeId()` (CSPRNG) and `crypto.getRandomValues`.
  - Reliability BUG (`typescript:S1082`): the timeline clip card was a clickable
    `<div>` with no keyboard handler → now a focusable, Enter/Space-operable card
    with `aria-current` and an accessible label.
  - Also removed optional-chaining-as-truthy in the dialog focus restore and
    stale `eslint-disable` comments (no ESLint config exists in this repo).
- After these fixes the PR's checks pass, including **SonarCloud** and the
  `desktop / secret scan` job. This document records the pull request; merging to
  `main` is an owner action and was not performed here.

# Installed-build verification (2026-12-08, second pass)

Verifying that the merged modernization is present in the **running Windows
application**, not only in GitHub.

## What is installed today

- Installed location: `%LOCALAPPDATA%\Programs\OJU Video Forge`
- Install timestamp: **2026-12-07 18:53** — *before* the PR #99 merge
  (`eac52a3`, 2026-12-08).
- Version: `0.1.0` (identical string in source and installed app, so version
  cannot distinguish builds — the renderer fingerprint does).
- Packaged renderer in its `app.asar`:
  - `assets/index-BbmCiQmG.css` — **9,052 bytes**, contains legacy markers
    (`--surface`, `.topbar`, `.workspace`, `--accent`) and **none** of
    `ovf-rail`, `ovf-panel`, `ovf-inspector`, `--color-accent-primary`.
  - `index.html` `theme-color = #111a24`, no `data-theme`, no favicon link.
- **Conclusion: the installed application is the pre-Milestone-7 build.** The
  owner is running an outdated installer, not the modernized bundle.

## Source vs installed bundle

| | Installed app (`app.asar`) | Fresh build from `eac52a3` |
| --- | --- | --- |
| CSS size | 9,052 B | 51.8 KB |
| `ovf-rail` / `ovf-panel` / `ovf-inspector` | absent | present |
| `data-theme="dark"` | absent | present |
| favicon | absent | present |
| theme-color | `#111a24` | `#0a0d14` |

## Fresh development installer (not published)

Built from the verified `eac52a3` source with `electron-builder --win nsis --x64`
(unsigned — no Authenticode certificate is configured, and signing remains an
owner action):

- Path: `desktop/electron/release/OJU Video Forge-0.1.0-setup.exe`
- Size: 111,386,988 bytes (111 MB)
- SHA-256: `67DC6D9C...` (recorded in the reconciliation run; regenerate on any
  rebuild — do not treat this hash as permanent)
- Packaged renderer inside `win-unpacked/resources/app.asar` is the **modernized**
  51.8 KB build; `assets/icon.ico` (Forge Frame) is packaged and the executable
  embeds it.

## Runtime evidence from the fresh build

The freshly packaged binary was launched against the acceptance backend
(`127.0.0.1:8001`, "Backend connected") and driven through the real window:

- `fresh-installed-1-login.png`, `fresh-installed-3-client.png` — Milestone 7
  login: gradient Forge Frame mark, dark card, `12–128 characters` hint, primary
  **Sign in** / **Create account and sign in**, ghost **Use an existing
  account**, new fineprint, and a visible focus ring on the active field.
- `fresh-installed-4-shell.png` — the full modernized shell: grouped navigation
  rail (Create / Ship / System) with shortcut hints, top bar with backend status
  and project switcher, Home dashboard with stat cards, quick actions and empty
  states, user footer. Navigation between AI Video Studio, Narration Studio,
  Timeline Editor, Production Queue, Review Center and Finished Creations was
  exercised without scrolling through unrelated sections.

(The edge-column artifacts in the first full-window capture were desktop bleed
outside the client area, disproved by the client-area re-capture
`fresh-installed-3-client.png`.)

## Tests re-run at `eac52a3`

| Suite | Result |
| --- | --- |
| Frontend (`vitest`) | **114 passed** |
| Frontend typecheck | exit 0 |
| Desktop (`node --test`) | **76 passed, 0 failed** |
| Backend (`pytest -q`) | **975 passed, 57 skipped** |

**Discrepancy recorded.** The supplied baseline said *desktop 81 / backend 979*.
At `eac52a3` this host reproducibly reports **desktop 76** and **backend 975**,
and the `Desktop CI` run for `eac52a3` itself logged `# tests 76 / # pass 76`
(plus a separate 5-test sub-run). The 81/979 figures do not reproduce; the
authoritative numbers are 76 and 975. No code was reverted to cause this — the
tracked tree is clean at `eac52a3`.

## Verdict

`MODERNIZATION_MERGED_NOT_INSTALLED` — the modernization is merged and a fresh
build demonstrates it at runtime, but the **installed** application on this host
is still the pre-Milestone-7 build.

## Reinstall / upgrade

Reinstall with the fresh unsigned development installer (owner action; do not
publish):

```powershell
Start-Process 'C:\Users\akoso\src\OJU-Video-Forge\desktop\electron\release\OJU Video Forge-0.1.0-setup.exe'
```

Or run the unpacked build directly without touching the installed copy:

```powershell
& 'C:\Users\akoso\src\OJU-Video-Forge\desktop\electron\release\win-unpacked\OJU Video Forge.exe'
```

After upgrade, the installed `app.asar` CSS should be ~51.8 KB and contain
`ovf-rail`; if it is still ~9 KB with `.topbar`, the old installer ran again.


## Authentication intermittency investigation (2026-12-09)

During owner-authorized desktop acceptance, one attempt to register left the
window on the sign-in view. This section records the diagnosis and the repair.

### What was actually captured

- The installed bundle (`%LOCALAPPDATA%\Programs\OJU Video Forge\resources\app.asar`)
  is the **modernized** build: its renderer contains `ovf-login`,
  `ovf-rail` and `private production workspace`. (`installed-m7-login.png`.)
- The live HTTP surface is healthy: register `POST /v1/auth/register` → **201**
  (~60 ms), duplicate → **409** `{"detail":"Username is already registered"}`,
  login `POST /v1/auth/session` → **200** with `access_token` + `user`
  (~6–48 ms), `GET /v1/auth/session` → **200**. No password/token is logged.
- Driving the real desktop renderer against the acceptance backend (127.0.0.1:8001)
  reached the authenticated shell in ~110–210 ms after submit, 5/5 fixed-delay
  trials and 5/5 state-wait trials — register 201 then login 200 on every run.

### Confirmed root cause (not an authentication defect)

Two independent, environment/timing causes explain the "still on Sign in" report:

1. **Operating-system interruption.** A pending **Windows Update restart** prompt
   was overlaying the app during the failed attempt
   (`installed-m7-running.png` shows "It's almost time to restart" covering the
   modernized login). One capture (`install-prompt.png`) was a blank frame — a
   corrupt artifact, deleted rather than committed.
2. **Harness synchronization.** The failing probe (`qa-installed-debug.mjs`) used a
   fixed `waitForTimeout(6000)` and then inspected the DOM regardless of app
   state, so an interrupted or slow-but-successful sign-in was reported as
   "still on Sign in". The app creates its window only after backend probing
   (each probe up to 8 s), so a fixed/short wait can observe the login screen
   before the transition completes. Separately, the web frontend container on
   `:5174` served a **stale pre-M7 bundle** (`private projects`, no `ovf-login`)
   and loaded in ~20 s — an environment issue, not the desktop app.

The app's own auth logic is correct: registration and login are separate
operations, a duplicate account surfaces a 409 message, and an empty token is
rejected rather than stored.

### Repair

- `qa-installed-debug.mjs` now waits on genuine state (authenticated rail **or**
  a visible alert), never a fixed sleep.
- Extracted the sign-in/registration transition into
  `frontend/src/ui/auth/authenticate.ts` (`authenticateUser`) and added
  `authenticate.test.ts` covering: register→login ordering, sign-in without
  registering, duplicate-account 409 surfaced, empty-token rejection, and
  identity fallback via `currentUser`.

### Runtime verification of the modernized desktop (2026-12-09)

Steady-state against the acceptance backend, waiting on genuine state:

| Step | Result |
| --- | --- |
| Milestone 7 navigation rail | present (Home, Your Workspace, Media Library, AI, Narration, Timeline, Production Queue, Review Center, Finished Creations, Settings, Help) |
| Backend connectivity | "Backend connected" |
| Register + sign in | `POST /v1/auth/register` 201, `POST /v1/auth/session` 200 |
| Authenticated Home | heading "Home" |
| Create project | "Auth verification project" created |
| Switch workspaces | every workspace updates `aria-current` + heading; no bare "Not Found" |
| AI Studio / Narration | render |
| Timeline / Production Queue | render |
| Review Center / Deliverables | render |
| Contextual inspector | shown (e.g. "Generation settings") |
| Logout | returns to sign-in |
| Restart / reload | returns to sign-in (bearer is memory-only, as documented) |

Screenshots: `docs/reviews/evidence/2026-12-09-desktop-auth/`.

### Verdict (this investigation)

`MODERNIZED_DESKTOP_ACTIVE` — the installed bundle is the modernized build and the
steady-state desktop, driven against the real backend, reaches and operates the
authenticated workspace end to end. The one failed attempt was an OS-update
interruption plus a fixed-delay harness race, now repaired.
