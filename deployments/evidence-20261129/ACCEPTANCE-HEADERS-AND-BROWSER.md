# Project Deliverables — header/streaming root cause and browser acceptance (2026-11-30)

**Classification: `DELIVERABLES_API_ACCEPTED_BROWSER_VERIFICATION_PENDING`**

The 2026-11-29 post-deployment run reported _missing_ `Content-Range` /
`Content-Disposition` headers and failing seeks. This record shows those were
**acceptance-harness reporting defects, not API defects**, and that no API, nginx,
frontend, or deployment change is required. Browser playback/seeking has **not**
been observed on this host yet (no agent session may obtain the operator password),
so the classification stays at _browser verification pending_.

---

## 1. Deployed identities — unchanged

| Service  | Image id (digest)                                                         | Restarts | Started    |
| -------- | ------------------------------------------------------------------------- | -------- | ---------- |
| api      | `sha256:6c621a3251033305e58ff783fbc47d8994c112e44251af42ee348e2f076a979f` | 0        | 2026-11-29 |
| frontend | `sha256:a4d272dcb40dbce1ee3171855d9a1cb34c3f2f15b3273da4ce9f7b8c047dd0ee` | 0        | 2026-11-29 |

`/health/ready` → `{"ready":true,...}`. No container was rebuilt, restarted, or
reconfigured during this work. No database, artifact, review, or ticket-key change.

## 2. Root cause of the "missing" headers

Two independent harness defects; neither involves the API.

**2a. Case-sensitive lookup over a `dict()` copy of the headers.**

`accept-deliverables.py` did `dict(resp.headers).get("Content-Range")`. An HTTP
header name is case-insensitive, and Starlette/uvicorn emit header _names_
lowercase on the wire. The dict therefore only has `content-range`, so the
canonical-case lookup returned `None` for a header that was present.

Proven locally with a throwaway uvicorn server — `deployments/evidence-20261129/wire-header-result.txt`:

```
wire: 'content-disposition': 'inline; filename="video.mp4"'
wire: 'content-range': 'bytes 0-9/100'
dict.get('Content-Disposition') -> None          <-- the defect
dict.get('content-disposition') -> 'inline; filename="video.mp4"'
Message.get('Content-Range')  -> 'bytes 0-9/100' <-- case-insensitive reader
```

Confirmed against the live API (credential-free, `Authorization: Bearer invalid-probe`):
`GET http://127.0.0.1:8000/...` returns lowercase names
(`date, server, content-length, content-type, x-correlation-id`), while the
nginx-fronted `:5173` shows canonical-case names only for headers _nginx adds_
(`X-Content-Type-Options`, `Cache-Control`, …). nginx passes the API's headers
through unchanged (`proxy_pass`, `proxy_buffering off`) — it is not stripping them.

**2b. Fixed seek offsets larger than the artifact.**

The seeks used `bytes=0-`, `bytes=500000-`, `bytes=1500000-` against a
112,948-byte file. Offsets 500 000 and 1 500 000 are past EOF, so **HTTP 416 is
the correct response**; the harness counted it as a seeking failure. The run
recorded `play_status: 200, play_bytes: 112948` — i.e. it downloaded the _whole_
file — yet `4_play_video` was `false` because the gate was `len(body) > 1_000_000`.

**Answer to the question posed: it was option 4 — an acceptance-harness reporting
defect.** The API response is correct (regression tests in
`tests/test_deliverables.py` assert exactly this, including the lowercase wire
names).

## 3. Header verification (API contract, from the pinned tests)

`tests/test_deliverables.py` — 58 passing checks in `pytest-deliverables-result.txt`.

| Case                            | Expected                                                                                         | Pinned by test                                                                                             |
| ------------------------------- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| Full download                   | `200`, `Content-Length`, `Accept-Ranges: bytes`, `attachment; filename="video.mp4"`, `video/mp4` | `test_download_is_byte_identical_and_sets_safe_headers`, `test_response_headers_are_lowercase_on_the_wire` |
| Range 206                       | `206`, `Content-Range: bytes a-b/size`, exact `Content-Length`, byte-equal window                | `test_range_windows_are_size_derived_and_byte_exact`                                                       |
| Unsatisfiable                   | `416`, `Content-Range: bytes */size`                                                             | same                                                                                                       |
| Inline preview (via `?ticket=`) | `200`, `inline; filename="video.mp4"`, `video/mp4` (no charset)                                  | `test_preview_inline_headers_survive_the_wire_casing`                                                      |
| ZIP package                     | `200`, `application/zip`, `attachment; filename="oju-deliverable-…zip"`                          | `test_package_contains_manifest_and_byte_identical_artifacts`                                              |

## 4. Corrected Range acceptance

`range_suite()` in `accept-deliverables.py` derives every window from the
delivered size and keeps a separate negative group:

| Case                 | Expectation                               |
| -------------------- | ----------------------------------------- |
| whole                | `200`, full length                        |
| beginning            | `206`, `bytes 0-(n-1)/size`, byte-equal   |
| middle               | `206`, exact `Content-Range`, byte-equal  |
| near_end             | `206`, exact `Content-Range`, byte-equal  |
| suffix (`bytes=-n`)  | `206`, `bytes size-n..size-1`, byte-equal |
| open_ended           | `206`, `bytes mid..size-1`                |
| unsatisfiable_start  | `416`, `bytes */size`                     |
| unsatisfiable_open   | `416`, `bytes */size`                     |
| suffix_zero          | `416`                                     |
| malformed (`items=`) | ignored → `200` full body                 |

A valid `416` is a pass. `deployments/evidence-20261129/harness-mutation-result.txt`
shows the new harness tests **fail** when the historical canonical-case lookup is
reinstated ("tests catch the defect"), so this cannot silently regress.

## 5. Browser playback / seeking — NOT YET OBSERVED

What is verified now:

- The deployed bundle contains the ticket path (`access-ticket/`, `preview/`,
  `ticket=`) and `preload:"metadata"` on the `<video>` element.
- Signed out, the page renders only the login form; the Deliverables section does
  not exist (`browser-driver-dryrun.cjs`, credential-free).
- The API preview route refuses a missing ticket (`401`) and a tampered ticket
  (`403`) — prior accepted evidence.
- nginx proxies the preview route on the same path and passes Range headers
  (`Range` request reaches the API; see §2a probe path).

What is **not** verified: an actual `<video>` play/pause/seek run in a signed-in
browser. The only account with access can be authenticated solely by a human.
That is exactly what `deployments/browser-accept-deliverables.cjs` records.

## 6. Duplicate project names

`ojutest` sees two projects named `counsel-desk`:

| UUID                                   | What it is                                    |
| -------------------------------------- | --------------------------------------------- |
| `028afed6-2fbf-450d-a85d-8efb2f0d710c` | a project `ojutest` owns, empty deliverables  |
| `fa2300f6-2704-4d9b-9c6d-4e6f390261a3` | the original 90-second narrated output        |
| `2f7db182-5237-40d9-b001-4009e97263e6` | `testproject-1`, the 5-second timeline render |

The harness's old cross-project probe used `028afed6…` as "a project the caller
cannot see" — it returned `200` because `ojutest` owns it. That is correct
behaviour, not a leak, and the harness now probes an unseen UUID instead
(`unseen_project_listing_status` must be `404`) plus a forged project/job/artifact
pairing (`forged_pairing_status` must be `404`). Selection is by UUID; nothing was
merged, transferred, or re-owned.

## 7. Five-second timeline deliverable (accepted, from 2026-11-29)

`0a23e9e8-7b51-4099-85a6-cf374d2f478c`, artifact
`90ca7a3d-6eaa-41f8-a5ab-34d7b80d4d1f`, 112,948 bytes, SHA-256
`870cfcb4908aba91ee9cc3aec9066d1c0674eafa00fd076919dbeffe1f465a1c`, matching the
listing and the packaged `video.mp4`. No narration WAV/SRT/VTT is expected for a
timeline render; the harness now reports those as `not_applicable`.

## 8. Full narrated-video delivery — separately pending

**`NARRATED_VIDEO_DELIVERY_ACCEPTANCE_PENDING_AUTHORIZED_PROJECT_ACCESS`**
(project `fa2300f6-2704-4d9b-9c6d-4e6f390261a3`, expected SHA-256
`7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90`).

The five-second timeline acceptance does **not** prove the full artifact set.
Membership was not altered; no access was granted to `ojutest`.

## 9. Incident containment (unchanged)

`c597c93a-6e01-46b3-b30f-15351b482bd5` and job
`3c6cbe2a-7a8e-466f-aec4-5c44b10d101f` remain excluded from approved deliverables.
No ticket-signing key, `APP_ENV`, or `DEV_SELF_REVIEW_*` setting was changed.

## 10. Operator steps to close browser acceptance

```powershell
# 1. Automated, recorded browser run (play/pause/seek + MP4 + ZIP):
$env:PLAYWRIGHT_NODE_MODULES = "<path to node_modules containing playwright>"
node deployments/browser-accept-deliverables.cjs `
  --project 2f7db182-5237-40d9-b001-4009e97263e6 `
  --json-out deployments/evidence-20261129/browser-acceptance.json
# It prompts for the password (hidden input). Leave --headless off to watch it.

# 2. Re-run the corrected API harness (records headers + size-derived ranges):
.\deployments\run-acceptance.ps1 -Project 2f7db182-5237-40d9-b001-4009e97263e6
```

A run is `PASS` only if `playback_observed`, `seek_observed`,
`mp4_download_verified`, and `zip_download_verified` are all true and there are no
failures. If browser events do not fire, the classification stays pending — do
not mark browser acceptance complete without them.

## 11. Security hardening still outstanding (documented separately)

`APP_ENV=development` and `DEV_SELF_REVIEW_*` are still present on the live API
(see `ACCEPTANCE-RECORD.md` §4). Not changed by this task.
