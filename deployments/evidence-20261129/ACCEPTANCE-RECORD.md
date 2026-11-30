# Project Deliverables — post-deployment acceptance record (2026-11-29)

**Classification: `DELIVERABLES_API_ACCEPTED_BROWSER_VERIFICATION_PENDING`**

> **Update 2026-11-30** — the authenticated API acceptance (as `ojutest`, project
> `testproject-1`) has since passed: login, listing, MP4 download with SHA-256
> match (`870cfcb4…a1c`, 112,948 bytes), preview, ZIP with a verified manifest,
> and access-control checks. The `Content-Range` / `Content-Disposition` `null`
> values and the failed seeks in that report were **acceptance-harness defects**
> (case-sensitive lookup over a `dict()` of lowercase wire headers; fixed seek
> offsets past EOF correctly answered `416`). See
> `ACCEPTANCE-HEADERS-AND-BROWSER.md`. No API or nginx change is required. Browser
> playback/seeking remains unobserved and is still the open item.

The authenticated user workflow has **not** been executed. The project's only member is
`akoso` (owner); no agent may set, reset, guess, or impersonate that credential, and no
long-lived token was supplied. Everything verifiable without a human login has passed.

---

## 1. Deployment verified (unchanged since deployment)

| Item                               | Value                                                                                                               |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| API image                          | `sha256:6c621a3251033305e58ff783fbc47d8994c112e44251af42ee348e2f076a979f`                                           |
| Frontend image                     | `sha256:a4d272dcb40dbce1ee3171855d9a1cb34c3f2f15b3273da4ce9f7b8c047dd0ee`                                           |
| `/health/live`                     | `{"ok":true}`                                                                                                       |
| `/health/ready`                    | `{"ready":true,"required":{"database":true,"redis":true}}`                                                          |
| Deliverables routes (live OpenAPI) | 5/5 registered                                                                                                      |
| Served bundle                      | `index-*.js` contains Project Deliverables, Preview, Download, ZIP, History, Provenance, Subtitles, audio, Approved |
| Container restarts                 | 0                                                                                                                   |

## 2. What passed without a human login

| Control                                                                       | Result                                                                                       |
| ----------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| Unauthenticated listing                                                       | `401`                                                                                        |
| Unauthenticated preview route                                                 | `401`                                                                                        |
| Forged ticket on preview route                                                | `401`                                                                                        |
| Ticket response carries no URL, only `ticket`/`expires_at`/`expires_in`       | confirmed                                                                                    |
| Preview reached via `?ticket=` after the app verifies the originating session | by design (`_optional_actor_or_ticket`)                                                      |
| Static bypass `/artifacts/video.mp4` via nginx                                | served SPA HTML, never media                                                                 |
| Target job artifacts                                                          | `video.mp4`, `narration.wav`, `narration.srt`, `narration.vtt`, `provenance.json`            |
| Contaminated narration `c597c93a…`                                            | in project `2f7db182…`, not `counsel-desk`; state `awaiting_procedure_review` (not approved) |
| Protected services (8)                                                        | byte-identical container id / image / start time; zero drift                                 |
| Database schema                                                               | `0011`, unchanged                                                                            |

Three jobs in `counsel-desk` are `approved`. Only one — the narrated video — carries the
registered SHA-256. The acceptance harness selects **by that hash**, not by list position.

## 3. Operator step (required to close acceptance)

```powershell
cd C:\Users\akoso\src\OJU-Video-Forge
.\deployments\run-acceptance.ps1
```

A hidden Windows prompt asks for the `akoso` password. It is piped to the child process
on **stdin** — never in an argument, never in an environment variable, never in history,
never printed. A short-lived session is created and discarded at exit.

The script performs the full §3 workflow and writes `acceptance-result.json` to this
directory, covering: listing and role, approved-product selection, MP4 SHA-256 vs
`7527f2c6…d90`, audio and subtitle downloads with per-file hash checks, HTTP Range on
three offsets, tampered / missing / cross-artifact ticket rejection, ZIP structure,
manifest integrity (per-entry SHA-256 + no foreign artifacts), path traversal, and
cross-project isolation against a second project the caller cannot see.

Then confirm the **browser** experience by hand at http://127.0.0.1:5173 — playback and
scrubbing in the `<video>` element are what the ticket path exists for, and only a human
viewing it can attest to the UI.

## 4. Remaining configuration risks (documented, not changed)

1. **`APP_ENV=development` + `DEV_SELF_REVIEW_*` on the live API.** Verified present.
   This relaxes the self-review prohibition for project `fa2300f6…` only. Highest risk
   of the five.
2. **`requirements-dev.lock.txt` is not reproducible** — it omits `setuptools`, which
   pip-tools now pulls transitively, so `pip install --require-hashes` aborts on a clean
   test-image build. I regenerated it only inside the throwaway worktree.
3. **Stale OCI defaults** — `ARG OCI_REVISION=0f942f8c…` still in `services/api/Dockerfile`.
   A build without `--build-arg` silently mislabels itself.
4. **Compose topology drift** — the live API was built from a different file set than
   `compose.dev.yaml` documents, and `compose.dev.yaml` still sets the frontend to the
   Vite `dev` target while production runs nginx.
5. **Worktree cleanup** — the temporary worktree has been removed. Several older
   detached worktrees under `~/.copilot`, `~/.local/share/kilo`, and `src/` remain;
   none were created by this work.

### Recommended remediation order (smallest scope first)

1. Remove `DEV_SELF_REVIEW_*` from the overlay and set `APP_ENV=production`, after
   confirming no in-flight review depends on the exception. One overlay edit + one
   targeted `up`. Highest risk, smallest change.
2. Regenerate `requirements-dev.lock.txt` with `--allow-unsafe --generate-hashes` and
   commit it, so the test image builds clean. No runtime effect.
3. Remove the `ARG OCI_REVISION` default (make it required) or default it to `unknown`
   so a missing `--build-arg` is visible.
4. Replace the ad-hoc file list with a single documented production compose entrypoint,
   then re-render and reconcile.
