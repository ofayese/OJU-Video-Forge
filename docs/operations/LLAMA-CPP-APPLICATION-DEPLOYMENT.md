# llama.cpp Application Integration — Deployment Readiness

## Status

### Status: READY_FOR_APPLICATION_DEPLOYMENT_AUTHORIZATION

The llama.cpp CUDA runtime is qualified (see `GGUF-QWEN2.5-7B-ACQUISITION-MANIFEST.md`
and the qualification script). This document covers the _application_ side: what must
be deployed for the qualified runtime to be reachable through the real API and worker,
and what must not change until the owner authorizes it.

## 1. Why the images needed rebuilding

`services/api/Dockerfile` and `services/worker/Dockerfile` already `COPY app/ ./app/`
wholesale, so they contain `app/inference_providers/` and the shared training
validators by construction. There is **no Dockerfile defect**. The deployed images were
simply older builds:

| Evidence                           | Deployed image        | Current source |
| ---------------------------------- | --------------------- | -------------- |
| `app/inference_providers/` present | **no**                | yes            |
| `sha256(app/training.py)`          | different from source | current        |

Evidence used the image, not a guess: `docker run --rm --entrypoint sh <image> -c
'sha256sum /opt/forge/app/training.py; ls /opt/forge/app/inference_providers'`.

## 2. Images built for deployment (not yet deployed)

Built from commit-labelled source with `docker compose ... build api render-worker`.

| Service         | Image                                  | Image digest                                                              |
| --------------- | -------------------------------------- | ------------------------------------------------------------------------- |
| api, dispatcher | `oju-video-forge-api:latest`           | `sha256:e6d7c61faa2d9110e26888150f759491f8c8ddec14c425e7c4dd3e27bdc0c4e5` |
| render-worker   | `oju-video-forge-render-worker:latest` | `sha256:ebccf5a830263faaf324370f0cb99b06a8e66a90d1b2000430f836bb1cdf4004` |

Both were verified to contain `app/inference_providers/` **and** a `training.py`
matching the working tree byte-for-byte.

## 3. Non-root startup

No workaround is required in source. `services/docker-entrypoint.sh` starts as root
only to re-chown the root-owned telemetry-state volume, then `exec gosu forge "$@"`.
Both images therefore run the application as UID 10001 (`id` verified in-image). The
worker Dockerfile additionally declares `USER forge`.

## 4. What still must be authorized

Deployment means replacing the `api`, `dispatcher` and `render-worker` containers.
That is **separate explicit owner authorization**. Nothing below has been executed.

### Services affected

`api`, `dispatcher`, `render-worker`. **Not** touched: ollama, comfyui, postgres,
redis, frontend, docling-ocr, watchtower.

### Rollback images (still present locally)

The table below is the **actual** pre-deployment state, read with
`docker inspect --format '{{.Image}}'` on the running containers on 2026-11-23 (capture:
`C:\ProgramData\OJU Video Forge\deployments\2026-11-23-checkpoint-2d0073f\evidence\running-config.json`).

| Service         | Rollback image                                     | Digest                                                                    |
| --------------- | -------------------------------------------------- | ------------------------------------------------------------------------- |
| api, dispatcher | `oju-video-forge-api:candidate-20261121`           | `sha256:dcc6ddb625c59459de25ce1cfda1666b3278f6baa53fe3260cdfe604b87439fc` |
| render-worker   | `oju-video-forge-render-worker:candidate-20261121` | `sha256:c73263ec4326c198019fe9bba1d71484a2d313ad0886d35a20c529b12d9f52ab` |

> **Correction (2026-11-23):** an earlier revision of this section repeated the section 2
> candidate digests as rollback targets. Those images were never deployed, so restoring
> them would have been a roll-forward, not a rollback.

Rollback = recreate the same three services against the digests above. No database or
volume change is involved. See `DEPLOYMENT-STAGING.md` for the exact command, the
canonical file list, and the known cleared-entrypoint deviation in the current state.

### Persistent data

Unchanged. The rebuild touches no volumes: `postgres-data`, `redis-data`,
`artifacts`, `telemetry-state` and `oju-llama-cpp-models` are not modified by a
recreate. No migration is added by this work.

### Configuration changes

**None required.** The rebuild is code-only:

- `TRAINING_TEXT_PROVIDER=ollama` stays the default.
- `TRAINING_TEXT_URL=http://ollama:11434` unchanged.
- `LLAMA_CPP_ENABLED` stays `false` in the shared runtime.
- Ollama vision routing (`AGENT_*`) unchanged.

llama.cpp becomes reachable only by an operator explicitly setting
`TRAINING_TEXT_PROVIDER=llama_cpp` **and** `LLAMA_CPP_ENABLED=true` together with the
qualified model identity — the fail-closed pair in `app/adapters.py`.

### Health and acceptance checks after deploy

1. `/health/live`, `/health/ready`, `/health/stack` return healthy.
2. `docker inspect` image digests match the table above.
3. Ollama training path still works (provider unchanged).
4. `GET /v1/projects/.../training-agent` reports the Ollama provider.
5. No new container restarts within the first 15 minutes.

### Confirmation

Ollama remains the default; llama.cpp is opt-in per-request-environment only.

## 5. Inference exclusivity (ADR-OVF-003) — still BLOCKED

The Redis lease serializes _admission_, not _execution_. Concrete failure mode that
remains unresolved:

- The worker requests a 3900 s TTL with a 30 s renew interval. If the renewer thread
  dies or Redis becomes unreachable mid-request, the lease expires after 3900 s **while
  the llama.cpp request is still executing**. A second waiter can then acquire the
  lease.
- llama.cpp runs `--parallel 1`: a second request is **queued**, not rejected, so the
  runtime will not stop the overlap for us.
- In-band ticks only fire where a `check()` hook runs; a blocking request with no
  streamed body emits none.

Closing this needs runtime-level cancellation/proof at the execution boundary, not a
lease tuning change. ADR-OVF-003 stays **Proposed** and strict end-to-end exclusivity
stays **BLOCKED**.
