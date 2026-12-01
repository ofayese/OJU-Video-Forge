# Project Deliverables — Targeted Deployment Runbook

**Status: PREPARED, NOT EXECUTED.** Production deployment is not authorized.
This document contains the exact commands for an owner to authorize and run.

- Implementation commit: `4002853` (deliverables only; the in-progress natural-TTS
  work in the worktree is deliberately **not** part of it and is not deployed by this plan)
- Baseline HEAD before this work: `eed9a4fe020971735f6a319f04708c80cafc81a7`
- Owner authorization: **REQUIRED** before executing any command below

## 1. Scope decision

Only two services change:

| Service    | Why                          | Change                             |
| ---------- | ---------------------------- | ---------------------------------- |
| `api`      | Delivery endpoints live here | New routes + `app/deliverables.py` |
| `frontend` | Deliverables UI              | New `ProjectDeliverables` section  |

`render-worker`, `dispatcher`, `migrate`, `postgres`, `redis`, `ollama`,
`comfyui` are **not** rebuilt or restarted: the worker's artifact registration
is unchanged, there is no schema change, and no migration is required.

Volume impact: **none**. The API keeps its existing `artifacts` / `uploads`
mounts and only reads them. No volume is created, removed, or re-initialised.

## 2. Pre-flight (read-only)

```powershell
cd C:\Users\akoso\src\OJU-Video-Forge

# Confirm the commit under deployment
git rev-parse HEAD                       # must start 4002853

# Record rollback references FIRST (images currently serving production)
docker inspect --format '{{.Image}}' oju-video-forge-api-1
docker inspect --format '{{.Image}}' oju-video-forge-frontend-1

# Confirm the production Compose renders (uses the real .env, not the dev file)
docker compose --env-file .env -f compose.yaml config --quiet
docker compose --env-file .env -f compose.yaml -f compose.gpu.yaml `
  -f 'C:\ProgramData\OJU Video Forge\deployments\compose.deploy-deliverables-4002853.yaml' config --quiet
```

## 3. Build the candidate images (no deployment)

```powershell
docker build -f services/api/Dockerfile --target runtime `
  -t oju-video-forge-api:deliverables-4002853 .

docker build -f frontend/Dockerfile --target production `
  -t oju-video-forge-frontend:deliverables-4002853 .

# Capture the immutable identity of each candidate
docker inspect --format '{{.Id}}' oju-video-forge-api:deliverables-4002853
docker inspect --format '{{.Id}}' oju-video-forge-frontend:deliverables-4002853
```

Then pin both digests in `compose.deploy-deliverables-4002853.yaml` (template
provided alongside this runbook), following the existing
`compose.deploy-frontend-narration-20261126.yaml` precedent: an **image-only**
overlay, digest-pinned, naming nothing but `api` and `frontend`.

## 4. Deploy (owner-authorized step)

```powershell
docker compose --env-file .env -f compose.yaml -f compose.gpu.yaml `
  -f 'C:\ProgramData\OJU Video Forge\deployments\compose.deploy-deliverables-4002853.yaml' `
  up -d --no-deps --force-recreate api frontend
```

`--no-deps` guarantees no upstream service is recreated. `--force-recreate` is
required because the images are digest-pinned.

## 5. Post-deploy acceptance (browser, real user)

1. Sign in as the project owner of `fa2300f6-2704-4d9b-9c6d-4e6f390261a3`.
2. Open the project → **Project Deliverables**.
3. Confirm `reset-app-registration (narrated)` is listed as an approved deliverable.
4. **Preview**: scrub the timeline; seeking must issue `206 Partial Content`.
5. **Download MP4**, then verify:

```powershell
Get-FileHash .\video.mp4 -Algorithm SHA256
# expected: 7527F2C64FDA1CD368845198047DB3D399BE3E3586539D13CB7DA82BEDC27D90
```

1. **Download complete package (ZIP)**: confirm `video.mp4`, `narration.wav`,
   `narration.srt`, `narration.vtt`, `provenance.json`, `manifest.json`, and that
   each entry hashes to the value in `manifest.json`.
2. Confirm the contaminated narration `c597c93a-6e01-46b3-b30f-15351b482bd5`
   does **not** appear anywhere in the listing.

## 6. Rollback (no data migration to reverse)

The change is image-only, so rollback is an image swap:

```powershell
$api = '<api image id captured in step 2>'
$web = '<frontend image id captured in step 2>'

docker tag $api oju-video-forge-api:rollback
docker tag $web oju-video-forge-frontend:rollback

# Roll back with an image-only overlay pinning the previous ids, then:
docker compose --env-file .env -f compose.yaml -f compose.gpu.yaml `
  -f 'C:\ProgramData\OJU Video Forge\deployments\compose.deploy-rollback.yaml' `
  up -d --no-deps --force-recreate api frontend
```

Rollback does not touch the database, the artifact volumes, reviews, or any
narration/job record — nothing in this change wrote to them.

## 7. What this deployment does NOT include

- The natural-TTS work (`speech_providers.py`, narration changes) in the
  worktree. It has its own tests and its own authorization.
- Any migration. There is none.
- Any change to render-worker behaviour. Deliverables reads the artifacts the
  worker already registers.
