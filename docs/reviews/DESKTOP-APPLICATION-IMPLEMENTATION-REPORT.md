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
