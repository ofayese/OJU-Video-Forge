# Project Deliverables — operator acceptance and verification (2026-11-29)

**Classification: `DELIVERABLES_API_ACCEPTED_BROWSER_VERIFICATION_PENDING`**

> **Update 2026-11-30** — the automated API acceptance has run and passed.
> See `ACCEPTANCE-HEADERS-AND-BROWSER.md` for the header/range root cause,
> the corrected harness, and the browser acceptance driver. What remains is a real
> signed-in `<video>` play/pause/seek run on this host.

The API and frontend are deployed and running from independently verified images.
Everything that can be checked without a human login has PASSED. What remains is the
authenticated human acceptance, because the only account with access to the project
is `akoso` (owner) and no agent may set, reset, or impersonate that credential.

---

## 1. Deployed identities

| Service  | Image id                                                                  | Source                        |
| -------- | ------------------------------------------------------------------------- | ----------------------------- |
| api      | `sha256:6c621a3251033305e58ff783fbc47d8994c112e44251af42ee348e2f076a979f` | isolated worktree `e9d3b315…` |
| frontend | `sha256:a4d272dcb40dbce1ee3171855d9a1cb34c3f2f15b3273da4ce9f7b8c047dd0ee` | `4002853`                     |

Rollback images (`oju-video-forge-api@sha256:2a6d7715…`, `oju-video-forge-frontend@sha256:62f572b6…`)
remain on disk and are pinned in `compose.rollback-deliverables-e9d3b31.yaml`.

## 2. Already verified (no human needed)

| Check                                  | Result                                |
| -------------------------------------- | ------------------------------------- |
| API `/health/live`                     | `{"ok":true}`                         |
| API `/health/ready`                    | `{"ready":true}` db+redis required    |
| Frontend SPA                           | HTTP 200, 543-byte index              |
| Unauthenticated `/v1/.../deliverables` | **401**                               |
| nginx `/artifacts/...` bypass          | returns SPA HTML, never media         |
| Frontend mounts                        | 0, `read_only`, user `nginx`          |
| API module hashes in image             | identical to source for all 5 modules |
| `app/speech_providers.py` in image     | **absent**                            |
| Protected services (8)                 | same container id, image, start time  |
| DB schema                              | `0011`, unchanged                     |

## 3. Operator acceptance — exact steps

Sign in as `akoso` in the browser (you have the password; I do not and will not set one).

### 3a. Browser walkthrough at http://127.0.0.1:5173

1. Log in as **akoso**.
2. Open project **counsel-desk**.
3. Confirm the **Project Deliverables** section is present.
4. Confirm `reset-app-registration (narrated)` is listed as an **approved** deliverable.
5. Click **Preview**, then scrub. Seeking must issue a `206 Partial Content` (DevTools → Network).
6. Click **Download video**. Save as `delivered-video.mp4`.
7. Click **Download package** (ZIP).
8. Confirm the contaminated narration `c597c93a…` does **not** appear anywhere.

### 3b. Byte-level verification (DOM-free, uses only your session token)

Obtain your own session token from the browser (DevTools → Application → Local Storage,
or the network `POST /v1/auth/session` response → `access_token`). Then:

```powershell
cd C:\Users\akoso\src\OJU-Video-Forge
$env:JWT = '<paste access_token here>'   # do not commit or share
python .\deployments\verify-deployed-deliverables.py --token $env:JWT --out-dir .
Remove-Item Env:JWT
Get-FileHash .\delivered-video.mp4 -Algorithm SHA256
```

Expected: `7527F2C64FDA1CD368845198047DB3D399BE3E3586539D13CB7DA82BEDC27D90`

The script is strictly read-only against the app: GET requests plus one POST that mints
a short-lived access ticket. It never writes a database row, never approves anything,
never regenerates media, and never prints the token. It reports:

- MP4 status, byte count, **SHA-256** vs the registered value
- Content-Type and Content-Disposition
- Range response status + `Content-Range`
- Ticket mint, preview-with-ticket, tampered-ticket rejection, cross-artifact-ticket rejection
- ZIP entry list, manifest keys, **per-entry SHA-256 vs manifest**, package video SHA-256
- Contaminated narration/job absence from the listing

## 4. Rollback

See `deliverables-deployment-README.md` in this directory. Both rollback overlays are
published and rendered-clean. Rollback touches only api+frontend; no database or
artifact change is involved.
