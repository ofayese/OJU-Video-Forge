# Kokoro natural TTS — deployment package (AUTHORIZATION REQUIRED)

Status: **prepared and technically validated, NOT deployed.** Production
containers were not recreated. Requires separate owner authorization.

- Source checkpoint: `28c34bc341a3aa27c7bf3526c5671af6be5713f9`
  (built in an isolated clone of the repository; nothing built from a mixed tree)
- Overlay: `compose.deploy-kokoro-tts.yaml`
- Model: `hexgrad/Kokoro-82M` @ `f3ff3571791e39611d31c381e3a41a3af07b4987`
  (Apache-2.0)

## 1. What this deploys

| Service         | Change                                                       |
| --------------- | ------------------------------------------------------------ |
| `api`           | image pin only (narration timing contract, speech catalog)   |
| `render-worker` | image pin + read-only Kokoro mount + 3 `TTS_*` env vars      |
| `frontend`      | image pin only (catalog-driven voice selector, timing panel) |

Nothing else. No migration, no schema change, no queue rename.

`postgres`, `redis`, `dispatcher`, `nginx`, `ollama`, `llamacpp`, `docling-ocr`
and `comfyui` are byte-identical in the rendered Compose config (verified by
comparing `docker compose config` output before/after the overlay, per service).

## 2. Immutable candidate images

| Service       | Image ID                                                                  | Size    |
| ------------- | ------------------------------------------------------------------------- | ------- |
| api           | `sha256:53b56b45e9be1f131ac84163aac00d88391864f600e77206c03412c9e82bab01`  | ~250 MB |
| render-worker | `sha256:79cac365a499a397d80364ed7264bdad3a9fb043162bfb582556a4b4f2d8394e`  | ~2.9 GB |
| frontend      | `sha256:70a55e87bec20416cd8f0bc8834864ae1d741d6cbec111e23824c1472cd7251c`  | ~350 MB |

All three carry `org.opencontainers.image.revision=28c34bc341a3aa27c7bf3526c5671af6be5713f9`.
`app/` files were hashed out of the built images and compared byte-for-byte against
the checkpoint (`app/speech_providers.py`, `app/narration.py`, `app/config.py`
verified again after the final build; all match).

## 3. Model provisioning (once, offline, on the host)

```powershell
python scripts\provision_kokoro.py --model-dir "C:\ProgramData\OJU Video Forge\models\kokoro"
python scripts\provision_kokoro.py --model-dir "C:\ProgramData\OJU Video Forge\models\kokoro" --verify
```

Writes `kokoro-v1_0.pth`, `config.json`, `voices/<voice>.pt` and
`provisioning.json` (per-file SHA-256 + revision). Refuses to write inside the
repository. The directory is mounted read-only at `/models/kokoro`.

The five audition voices are acquired: `af_heart`, `af_bella`, `af_nicole`,
`am_michael`, `bf_emma`. The other declared voices remain authorable in the
catalog but are not on disk, so a render selecting one fails closed with
`tts_kokoro_voice_missing` rather than downloading anything.

## 4. Deploy (only after authorization)

```powershell
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml `
  -f compose.ollama.yaml -f compose.narration.yaml `
  -f compose.deploy-kokoro-tts.yaml up -d --no-deps api render-worker frontend
```

`--no-deps` is deliberate: it recreates exactly the three named services.

Post-deploy, read-only checks:

1. `GET /v1/speech/voices` → `kokoro.status == "ready"`,
   `default_provider == "kokoro"`, five voices.
2. A **disposable** project + short script → expect `complete` and an SRT whose
   last cue ends at the measured speech.
3. The same script in a 90 s window → expect `timing_revision_required`.
4. `job d61b1186` / artifact `cf8dcd4d` still hash to `7527f2c6…d90`.

## 5. Rollback

Previous running images (captured live with
`docker inspect --format '{{.Image}}' <container>` before any change):

| Service       | Image ID                                                                  |
| ------------- | ------------------------------------------------------------------------- |
| api           | `sha256:6c621a3251033305e58ff783fbc47d8994c112e44251af42ee348e2f076a979f` |
| render-worker | `sha256:4a851137f69434f8532ab4fda3ba5b5930da054e001dc02fbc1062bd2e6dddcc` |
| frontend      | `sha256:a4d272dcb40dbce1ee3171855d9a1cb34c3f2f15b3273da4ce9f7b8c047dd0ee` |

Rollback is the reverse overlay (same file with the three `image:` lines
replaced by the IDs above) and the same `up -d --no-deps`. No downgrade step is
needed: no migration was applied. Artifacts produced under the new gate stay
valid (provenance gains `tts.coverage`; nothing is removed).

## 6. Resource measurements (CPU, no GPU)

Measured inside the candidate image under `--read-only --memory 4g --cpus 2`:

- Peak RSS: ~1.4 GB (82M model + PyTorch CPU runtime), stable across repeated calls.
- Real-time factor: ~0.12 (≈8× faster than real time) on 2 CPUs.
- Output: 24 kHz from Kokoro, finalised to the narration container
  (22.05 kHz mono `pcm_s16le`).
- No GPU lease, no telemetry admission bypass: Kokoro runs on CPU and does not
  touch `heavy_inference_lease`.

The existing 4 GB / 2 CPU worker limit is retained; it has ~2.6 GB headroom.

Measured (ERE, 2026-11-30, candidate image, read-only rootfs, 4 GB / 2 CPU):

| Metric                          | Value                                        |
| ------------------------------- | -------------------------------------------- |
| Peak RSS (model + runtime)      | ~1.33–1.40 GB                                |
| Model load                      | ~1.5–2.0 s                                   |
| Pipeline init                   | ~0.1–0.4 s                                   |
| First utterance (15 words)      | ~1.9–2.7 s wall → RTF ≈ 0.15–0.20            |
| Steady-state                    | RTF ≈ 0.12 (≈8× faster than real time)       |
| Output                         | 24 kHz → finalised 22.05 kHz mono PCM        |
| Repeat determinism             | bit-different bytes per run (not seeded)     |

## 7. Outstanding items (reported, not changed here)

- `APP_ENV` / `DEV_SELF_REVIEW_ENABLED` / `DEV_SELF_REVIEW_PROJECTS` are
  **not** touched by this package. Their current values remain an outstanding
  security item, reported separately.
- H.264 remains PARTIAL (see AGENTS.md S5). This package fixed the false
  `derived_visual_stream_changed` failure on `render_profile: h264_aac`, so the
  path now works; it is still not the default.
