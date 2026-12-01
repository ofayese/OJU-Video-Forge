# Corrected Narration Deployment: API Provenance and Silent-Video Workflow

Status: **prepared, not deployed.** No service was recreated; no narration job was
submitted; the uploaded video was read only.

Supersedes the API image recommendation in
`docs/operations/NARRATION-ASR-DEPLOYMENT-READINESS.md`, which named a
historically older API image.

## 1. API image regression, corrected

| Image                                          | Revision label | Contains `e809d6d` procedure fix | Contains `2690052` self-review |
| ---------------------------------------------- | -------------- | -------------------------------- | ------------------------------ |
| `sha256:0f629317…` (running)                   | `0f942f8c…`    | yes                              | **no**                         |
| `sha256:bfa69592…` (rejected candidate)        | `0f942f8c…`    | yes                              | **no**                         |
| `oju-video-forge-api:checkpoint-c8333d1` (new) | `c8333d19…`    | yes                              | **yes**                        |

The rejected candidate was built from the same older revision as the running
container, so deploying it would have been a sideways or backwards move. It is not
used anywhere in the deployment package.

Both `services/api/Dockerfile` and `services/worker/Dockerfile` hardcoded
`org.opencontainers.image.revision="0f942f8c…"` as a literal, which is why the
label could not distinguish builds. Both now take `ARG OCI_REVISION` /
`ARG OCI_VERSION` with the old value as a default, so argument-free builds still
work while real builds record the commit they came from. `services/narration/
Dockerfile` gained the same labels (it had none).

Verified in the new image: 42 routes, byte-identical route set to the running
image (no removed or added path), `dev_self_review_policy` and
`procedure_evidence_changed` present, `_frame_rate_close` present.

## 2. Qualified worker

`oju-video-forge-render-worker:asr-c8333d1` (rebuilt from current source with
`OCI_REVISION=c8333d19…`; replaces the earlier `asr-2690052` tag, same base but
now carrying the OCR-budget fix and provenance labels).

Confirmed: faster-whisper 1.2.1 / ctranslate2 4.9.0; pinned model SHA-256 and
revision unchanged; `/models/asr` read-only; `USER 10001:10001`; `video` queue
(`python -m app.worker`); artifacts/uploads/telemetry mounts intact; on
`narration-ocr` only for OCR; no exposed ports; no added capabilities.
The formal harness passes all functional and isolation checks.

## 3. Silent-video workflow

The recording is a Microsoft Entra admin-centre walkthrough of app registration
(Authentication blade, redirect URIs, client secret). Its audio is digital
silence, so no transcript can exist.

**Option A - `silent_training`** (recommended): samples up to 12 frames, drops
near-identical ones, OCRs each, persists every frame as a JPEG artifact, builds
one evidence-bound step per frame with `uncertainty: [click, keyboard, intent,
visual]`, and stops at `awaiting_procedure_review`. The owner fills in each step's
description against the attached frame, and only accepted evidence can reach the
training draft.

**Option B - `narration` with manual authoring**: supported. An empty transcript
yields a single `manual-1` segment with `evidence: [all frame ids]`; the owner
edits it via `PUT /script`, which re-validates timing and evidence references and
invalidates any prior approval.

Option A is recommended: it is the workflow designed for this case, it requires
each step to name its frame, and it prevents unverifiable prose from being
attached to a screen the owner did not check.

**Evidence quality:** with the OCR budget fix (S4), all 7 kept frames OCR
successfully and return the real on-screen text. Vision is not required to
identify what the screens say. It cannot and does not claim to identify every
click, keystroke or intent - the per-step `uncertainty` list says so explicitly.

## 4. Two defects found and fixed

1. **OCR pass budget starved every frame after the second.** The whole scene pass
   shared a fixed 30 s gate, but one 960x540 CPU OCR frame takes 12-15 s, so on a
   real recording frames 2+ always reported `ocr_status: unavailable` (measured:
   2 of 12 frames OCR'd). The pass budget now scales per frame
   (`OCR_SCENE_FRAME_TIMEOUT * frame_count`, capped at
   `OCR_SCENE_PASS_MAX_TIMEOUT = 600 s`) with a per-frame ceiling, so one slow
   frame cannot consume the whole allowance. Measured after the fix: 7 of 7 kept
   frames OCR'd, 89.7 s of video.
2. **Stale hardcoded OCI revision** in both Dockerfiles (S1).

## 5. Deployment differences (prepared)

Overlay: `compose.deploy-corrected-narration.yaml`, applied after
`compose.narration.yaml`. `docker compose … config --quiet` passes.

| Service                             | Change                                                                                                                                                                            |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| api                                 | image -> `oju-video-forge-api:checkpoint-c8333d1`; `APP_ENV=development`, `DEV_SELF_REVIEW_ENABLED=true`, `DEV_SELF_REVIEW_PROJECTS=fa2300f6-…`                                   |
| render-worker                       | image -> `oju-video-forge-render-worker:asr-c8333d1`; gains `narration-models:/models/asr:ro`, `narration-ocr` network, `NARRATION_ASR_MODEL` (all from `compose.narration.yaml`) |
| dispatcher                          | unchanged                                                                                                                                                                         |
| postgres / redis / ollama / volumes | unchanged                                                                                                                                                                         |

Merged config verified: worker networks `agent-inference, control, inference,
narration-ocr`; mounts include `/models/asr`; `NARRATION_ASR_MODEL` set; no
published ports; API keeps its gosu entrypoint and three networks.

## 6. Rollback

| Service       | Roll back to                                                              |
| ------------- | ------------------------------------------------------------------------- |
| api           | `sha256:0f6293174297f58c6fd19871e6b7e9919037444d5d61bb4063af8d7124b42796` |
| render-worker | `sha256:221b6f00792c2f979ceb7b19708658a7fea09f3b415e3d227ff15bbd3c5147d4` |

Drop the overlay and the two `DEV_SELF_REVIEW_*` variables. No migration is
involved; existing narrations and artifacts are unaffected.

## 7. Post-deploy acceptance

1. `GET /health/ready` ready; API starts as uid 10001 via gosu.
2. Worker joins `video`, uid 10001, `/models/asr` readable.
3. `POST /v1/projects/fa2300f6-…/narrations` with
   `workflow=silent_training`, `ocr=true`, `vision=false` ->
   `stage=awaiting_procedure_review` with 7 frame artifacts.
4. Owner reviews steps; audit records `procedure_approved:<rev>`.
5. `POST /training-draft` -> `awaiting_script_approval`; owner approves with
   `script_approved:<rev>:development_self_review` and a `review_provenance` entry.
6. `POST /render` -> artifact; video stream preserved, narration audio added.
