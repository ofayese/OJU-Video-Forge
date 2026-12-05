# Implementation gap matrix — 2026-12-03

Source-backed status of each subsystem, established by reading the current
checked-out source and by the executable evidence in
`docs/reviews/evidence/2026-12-03-baseline/`. Status vocabulary follows
AGENTS.md S2 (PASS/PARTIAL/BLOCKED/NOT TESTED) and the recovery task's
classifications. **Source location proves wiring, not runtime acceptance**;
only rows marked with an evidence file are runtime-verified.

| Subsystem                               | Status                                                                | Source                                                                         | Runtime evidence                                                                                                                                        | Remaining gap                                                                  |
| --------------------------------------- | --------------------------------------------------------------------- | ------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ | ------------------------- |
| Local auth (register/session/revoke)    | VERIFIED_COMPLETE                                                     | `app/auth.py`, `app/api.py:660-733`                                            | `test_auth_projects.py` (full suite)                                                                                                                    | —                                                                              |
| Project membership + isolation          | VERIFIED_COMPLETE                                                     | `app/api.py:736-1030`                                                          | `test_auth_projects.py`, `test_vertical_slice.py::test_slice_isolation…`                                                                                | —                                                                              |
| Media upload (video/audio)              | VERIFIED_COMPLETE                                                     | `app/api.py:1139-1217`, `808-854`                                              | `test_media_upload.py`, `test_vertical_slice.py`                                                                                                        | —                                                                              |
| Timeline composition → job spec         | VERIFIED_COMPLETE                                                     | `app/api.py:1069-1136`                                                         | `test_vertical_slice.py` (idempotent submit)                                                                                                            | —                                                                              |
| Deterministic render (worker+FFmpeg)    | VERIFIED_COMPLETE                                                     | `app/worker.py:607-673`, `app/rendering.py`                                    | `test_render_worker.py::test_real_worker_render_records_provenance`; `render/render-evidence.json` (h264 1280×720, sha256 reproducible across two runs) | H.264 only when profile/annotations request it (PARTIAL default, AGENTS.md S5) |
| Audio mux into render                   | VERIFIED_COMPLETE                                                     | `app/rendering.py` (audio mix)                                                 | `test_vertical_slice.py` asserts an `audio` stream in the output                                                                                        | —                                                                              |
| Artifact retrieval + integrity          | VERIFIED_COMPLETE                                                     | `app/api.py:2099-2170` (job artifact), `1388-1450` (project artifact)          | `test_vertical_slice.py` (download + SHA match + reopen)                                                                                                | —                                                                              |
| Job state machine + dispatch outbox     | VERIFIED_COMPLETE (logic) / BLOCKED (Redis delivery in this host run) | `app/core.py` TRANSITIONS, `app/dispatcher.py`                                 | `test_job_dispatch.py` (DB/Redis suites skip without APP_ENV=test)                                                                                      | Live Redis delivery not exercised in the slice (worker driven directly)        |
| Cancel / retry / failure paths          | IMPLEMENTED_NOT_RUNTIME_VERIFIED                                      | `app/api.py:2173-2096`, `worker.execute` except paths                          | `test_render_worker.py` failure tests                                                                                                                   | End-to-end retry via RQ not run here                                           |
| Narration (espeak-ng + Kokoro)          | IMPLEMENTED_NOT_RUNTIME_VERIFIED                                      | `app/narration_jobs.py:168+`, `services/narration/Dockerfile*`                 | `test_narration_*` unit suites pass; **no live Kokoro synthesis this session**                                                                          | Needs the narration container + model weights to prove real TTS→render         |
| Training drafts / agent adapter         | IMPLEMENTED_NOT_RUNTIME_VERIFIED                                      | `app/training.py`, `app/agents.py`                                             | `test_training*`; adapter disabled by default (`AGENTS_ENABLED=false`)                                                                                  | Requires an enabled adapter to prove live generation                           |
| ComfyUI / Wan 2.2 GPU generation        | BLOCKED_BY_EXTERNAL_DEPENDENCY                                        | `app/comfyui.py`, `app/worker.py:_generate_wan22`                              | `test_comfyui*` with fakes                                                                                                                              | Needs a reachable ComfyUI+GPU; `COMFYUI_ENABLED=false` by default              |
| Frontend (React/Vite/TS)                | VERIFIED_COMPLETE (build+tests)                                       | `frontend/src`                                                                 | `frontend-test.txt` (104 passed), `frontend-typecheck.txt`                                                                                              | Browser upload→download acceptance not run (no live stack this session)        |
| Observability (health, structured logs) | IMPLEMENTED_NOT_RUNTIME_VERIFIED                                      | `app/api.py:122-129,566-657`                                                   | —                                                                                                                                                       | `/health/ready                                                                 | stack` need live DB+Redis |
| Security exception gate                 | VERIFIED_COMPLETE (fail-closed)                                       | `.github/workflows/ci-security.yml`, `scripts/validate_security_exceptions.py` | `security-tests.txt` (75 passed); hosted run `47117751406` fails closed at 56                                                                           | No active exception; owner approval pending                                    |

## What this session actually executed (summary)

- Full pytest: **972 passed, 52 skipped, 0 failed** (`pytest-full-final.txt`).
- Ruff / compileall / repository / acceptance-register / dependency-lock /
  owner-register validators: all exit 0 (see the report addendum).
- Compose dev + GPU `config --quiet`: exit 0.
- Frontend typecheck + tests: 104 passed.
- New `tests/test_vertical_slice.py`: 2 passed with **real FFmpeg** render,
  including audio-mux and cross-user isolation.
- New `scripts/acceptance_render_slice.py`: produced a real H.264 artifact with
  matching provenance SHA-256 (`render/render-evidence.json`).

## What remains genuinely unverified

- Live Redis dispatch delivery, worker-restart recovery on a running stack.
- Real Kokoro narration producing audio that lands in a rendered video (needs
  the narration container + weights).
- ComfyUI/Wan GPU generation (needs GPU + reachable service; disabled).
- Browser-driven upload→download acceptance.
- Backup restoration on real data.

## Live-stack integration update (2026-12-03, second session)

Executed against an isolated `oju-video-forge-integration` Compose project built
from this branch's HEAD, with real Postgres 17, Redis 7, RQ, dispatcher, render
worker, and the nginx frontend serving `127.0.0.1:5175`. Evidence under
`docs/reviews/evidence/2026-12-03-baseline/`.

### Bug fixed in this session

- **`compose.yaml` dispatcher could not start on a clean stack.** It runs the api
  image (gosu entrypoint) but, unlike `api`, had no way to drop privileges under
  `cap_drop: [ALL]`, so it restart-looped with `failed switching to "forge":
  operation not permitted` and *no outbox row was ever delivered to Redis*.
  Fixed by running the dispatcher directly as the non-root user
  (`user: "10001:10001"`, `entrypoint: []`) with no added capabilities — this keeps
  the "only the api adds capabilities" guard intact. Pinned by
  `tests/test_compensating_controls.py::test_dispatcher_runs_non_root_without_added_capabilities`.
  Verified live: dispatcher Up as `forge`, `CapAdd=null`; full render smoke still
  PASSes through the real queue afterwards.

### Phase results (all real, this session)

| Capability | Status | Evidence |
| --- | --- | --- |
| API → Redis → dispatcher → worker → FFmpeg → artifact → status | VERIFIED_COMPLETE | `live-stack-smoke.txt` (`result: PASS`, h264 640×360 + AAC 48k stereo, sha256 `02a09e63…`, full audit chain) |
| Long render through the queue | VERIFIED_COMPLETE | `live-stack-interrupt.txt` (120s h264 1280×720 output) |
| Idempotency + cross-user isolation | VERIFIED_COMPLETE | asserted in `live-stack-smoke.txt` |
| Live cancellation + concurrency | VERIFIED_COMPLETE | `cancel_probe`: job A cancelled→`cancelled`, job B completed independently |
| Worker-restart recovery | VERIFIED_COMPLETE | `worker-restart-recovery.txt`: interrupted job→`failed` (explicit), resubmit→`awaiting_review` |
| Browser end-to-end (auth→project→upload→timeline→render→download→reopen) | VERIFIED_COMPLETE | headless browser: job `awaiting review`, downloaded `oju-render.mp4` = h264 640×360 5.0s sha256 `e77da10e…` (matches DB); reopen in fresh context shows persisted project |
| Real Kokoro synthesis (current HEAD) | VERIFIED_COMPLETE | `kokoro-real-synthesis.txt`: `ready`, 288,934-byte WAV @22050Hz, pipeline initializations=1 (cache reuse) |
| Kokoro narration → video mux | VERIFIED_COMPLETE | `kokoro-narration-mux.mp4`/`.json`: real Kokoro WAV muxed to h264+AAC 22050Hz, FFprobe validated, sha256 `91e26817…` |
| Narration → render via product API | PARTIALLY_IMPLEMENTED (by design) | Gated behind human script approval (`/v1/projects/{id}/narrations` → approve → synthesize). Not self-approved (AGENTS.md S9 security boundary); media-layer mux verified directly |
| Ollama provider | VERIFIED_COMPLETE (reachable) | `/api/tags` 200 from agent-inference network; models `qwen2.5:7b-instruct`, `qwen3-vl:4b`; not wired as TRAINING_TEXT in integration (disabled default) |
| ComfyUI / Wan 2.2 generation | BLOCKED_BY_EXTERNAL_DEPENDENCY | ComfyUI 0.44.0 live from worker net, RTX 5070 Ti 17.1GB, Wan nodes present, **no checkpoint weights loaded**; `comfyui_enabled=false` in integration. Model weights need owner approval to download |
| AI generation in integration stack | disabled (correct fail-safe) | browser shows `wan22-ti2v-5b · disabled`; deterministic rendering unaffected |

### Outage-mode note

`docker_render_smoke --outage` expects `dispatch_pending` when the dispatcher is
down. Observation: with the dispatcher stopped but Redis up, the job is enqueued
at submit time and the worker still completes it (status `queued`→`awaiting_review`).
The assertion is a test-expectation mismatch (it assumes Redis is also down), not
an application defect; it is recorded in `live-stack-outage-NOTE.txt` rather than
"fixed" by weakening anything.

### Still not verified

- Narration→render through the full product API without human approval (deliberately
  not crossed: it is the review gate).
- ComfyUI/Wan GPU generation (no weights).

### Backup/restore rehearsal (completed)

- `backup-restore-rehearsal.txt`: `pg_dump -Fc` of the integration DB (68,797 bytes)
  restored into a throwaway `forge_restore` database; row counts for `users`,
  `projects`, `jobs`, `workflow_artifacts` all match (19/19, 14/14, 12/12, 8/8);
  restore DB dropped afterwards. The live `forge` database was never modified.
