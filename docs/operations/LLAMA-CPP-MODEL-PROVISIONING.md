# llama.cpp GGUF Model Provisioning

Reproducible, portable provisioning of the llama.cpp model environment: the Docker
volume is the canonical runtime model location, and the same installation can be
recreated on another computer from verified local artifacts or an authorized pinned
download.

**Nothing in this document starts llama.cpp.** Provisioning prepares storage; runtime
qualification is a separate, explicitly authorized step.

- Engine: `scripts/model_provisioning.py`
- Entry point: `scripts/Provision-LlamaCppModels.ps1`
- Bootstrap: `scripts/Initialize-OjuForgeModelStorage.ps1`
- Manifest: `config/models/llama-cpp-models.yaml`
- Acquisition evidence: `docs/operations/GGUF-QWEN2.5-7B-ACQUISITION-MANIFEST.md`

## 1. Architecture and storage ownership

```
host (Windows / Linux)                  Docker                       container
┌────────────────────────┐   import   ┌──────────────────────┐   ro   ┌───────────┐
│ verified GGUF shards   │ ─────────▶ │ volume               │ ─────▶ │ llama-cpp │
│ (source, never deleted)│  helper    │ oju-llama-cpp-models │ /models│ :8080     │
└────────────────────────┘  container │  /qwen2.5-7B-…GGUF/  │        └───────────┘
                                       └──────────────────────┘
```

- **Ownership.** The named volume `oju-llama-cpp-models` is the canonical runtime
  model location. `compose.llamacpp.yaml` pins that exact name via `name:`, so Compose
  never creates a project-prefixed duplicate such as
  `oju-video-forge_llama-cpp-models`. Provisioning and runtime therefore address the
  same volume.
- **Read-only at runtime.** The container mounts `/models` `read_only: true`. Only the
  provisioning step mounts the volume writable, and only for the copy.
- **Images stay clean.** Model weights are never baked into an image, committed to Git,
  or written to a container's writable layer.
- **Sources are preserved.** The host copy of the artifacts is never deleted or
  modified; the volume is a second, verified copy.

Canonical in-volume layout (from the manifest, not hardcoded):

```
/models/qwen2.5-7B-Instruct-GGUF/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf
/models/qwen2.5-7B-Instruct-GGUF/qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf
```

## 2. Requirements

| Requirement | Notes                                                                                |
| ----------- | ------------------------------------------------------------------------------------ |
| Docker      | Docker Desktop with WSL2 (Windows) or Docker Engine (Linux), Linux-container backend |
| PowerShell  | 7 recommended; the scripts also parse under Windows PowerShell 5.1                   |
| Python 3.12 | Runs the provisioning engine; `pyyaml` required                                      |
| Disk        | At least the model size free at both source and destination (~4.36 GiB here)         |
| Network     | Only for authorized downloads; not needed for offline import                         |

## 3. Model manifest

`config/models/llama-cpp-models.yaml` is host-agnostic — no absolute paths, no drive
letters. Each model entry carries:

| Field                                  | Purpose                                                  |
| -------------------------------------- | -------------------------------------------------------- |
| `display_name`, `role`, `provider`     | Identity and intended inference role                     |
| `source.repository`, `source.revision` | Upstream identity; revision must be a 40-char commit SHA |
| `source.license`                       | License identifier                                       |
| `quantization`                         | e.g. `Q4_K_M`                                            |
| `model_directory`                      | Directory created inside the volume                      |
| `entry_point`                          | First shard llama.cpp is pointed at                      |
| `artifacts[].name/size/sha256/lfs_oid` | Exact expected bytes and digests                         |
| `split.count`, `split.total_tensors`   | Split-GGUF consistency requirements                      |
| `requirements`                         | Established serving-engine facts only                    |
| `status`                               | `approved` \| `staged` \| `qualified` \| `deprecated`    |

Schema validation rejects: a moving revision (`main`/`latest`), a non-40-char SHA, a
malformed SHA-256, an unsafe path segment, an entry point that is not one of the listed
artifacts, and a `split.count` that disagrees with the artifact list.

**Adding a model** means adding an entry under `models:` — the engine, the scripts and
the Compose overlay need no change.

## 4. Modes

```
Provision-LlamaCppModels.ps1 -Mode <Mode> [-DockerVolume <name> | -Destination <path>]
```

| Mode       | Mutates?           | Purpose                                                         |
| ---------- | ------------------ | --------------------------------------------------------------- |
| `Inspect`  | no                 | Report model identity, destination state, per-artifact presence |
| `Import`   | yes                | Copy verified local artifacts into the destination              |
| `Verify`   | no                 | Re-check destination against the manifest                       |
| `Repair`   | yes                | Re-copy only missing or corrupt artifacts                       |
| `Export`   | no (writes bundle) | Verified bundle + `SHA256SUMS` for offline transfer             |
| `Download` | —                  | **Not implemented** — acquire with `scripts/fetch-qwen-gguf.py` (see §6) |

Parameters: `-ManifestPath`, `-ModelId`, `-SourceDirectory`, `-DockerVolume`,
`-Destination`, `-BundleDirectory`, `-VerifyOnly`, `-DryRun`, `-AllowDownload`,
`-ForceRepair`, `-CheckGguf`, `-ReportPath`, `-UtilityImage`.

Exit codes are stable and machine-readable:

| Code | Meaning                                            |
| ---: | -------------------------------------------------- |
|    0 | Success                                            |
|    2 | Usage error                                        |
|    3 | Manifest invalid                                   |
|    4 | Source artifact missing                            |
|    5 | Integrity failure (size/hash mismatch, corruption) |
|    6 | Another provisioning run holds the lock            |
|    7 | Docker unavailable                                 |
|    8 | Download not authorized / unsupported              |
|    9 | Insufficient space                                 |

## 5. Idempotency, staging and recovery

- **Hash-based skipping.** A destination artifact whose size _and_ SHA-256 match is
  skipped; its timestamp is not touched.
- **Staged promotion.** Each copy is written to `.<name>.partial` and `fsync`ed, then
  re-hashed and atomically renamed. A file only appears under its canonical name after
  it has been proven complete.
- **Interruptions.** A failed copy deletes its own staging file. A stale `.partial`
  from an earlier run is never trusted or promoted. Re-running resumes by re-copying
  only what is still wrong.
- **Mismatch is evidence.** An existing destination file that does not match is
  preserved and the run fails. `-ForceRepair` renames it to
  `<name>.rejected-<epoch>` before writing the correct bytes — nothing is deleted.
- **Concurrency.** A lock directory with an `owner` file serializes runs; a second run
  exits 6.
- **Volume contents preserved.** Only the target model's own directory is written;
  unrelated model directories are untouched.
- **No silent upgrades.** Older verified revisions are never removed automatically.

## 6. Acquisition

`-Mode Download` is **not implemented** and is not planned to be. The verified and
tested acquisition path is `scripts/fetch-qwen-gguf.py`, which is pinned to the
manifest revision, resumes through HTTP Range, and refuses a `200 OK` on a continued
transfer rather than overwriting existing bytes.

There is deliberately **one** acquisition implementation. `Provision-LlamaCppModels.ps1`
is a *provisioning* entry point (inspect/import/verify/repair/export) and does not
download; the acquisition tool is a separate supported entry point. The two are used
in sequence, sharing the same manifest values (`config/models/llama-cpp-models.yaml`):

```powershell
# 1. Acquire into the script's fixed TARGET_DIR (authorization required)
python scripts\fetch-qwen-gguf.py
# 2. Import the verified artifacts into the runtime volume
.\scripts\Provision-LlamaCppModels.ps1 -Mode Import -DockerVolume oju-llama-cpp-models `
    -SourceDirectory 'C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF'
```

The authorized-download requirements are satisfied inside that tool, not by command
line flags:

| Requirement | How it is enforced |
| --- | --- |
| Explicit authorization | Running the tool at all is the authorization act; it is never invoked by the provisioning modes, Compose, or CI |
| Immutable revision | `REVISION` is a literal 40-char commit SHA (`bb5d59e0…`); `main` is never used |
| Expected upstream identity | `ARTIFACTS` carries the exact byte size and SHA-256 for each of the two shards |
| Post-download verification | Both shards are re-hashed after transfer and the run reports `ALL_VERIFIED`; a mismatch fails the run |
| Resumability | HTTP Range continuation, and a `200 OK` on a continued transfer is refused so existing bytes are never overwritten |

`-Mode Download` remains declared in the parameter set so an existing orchestration
script fails loudly with exit 8 (`download requested but unsupported`) instead of
silently doing nothing. Delegating to `fetch-qwen-gguf.py` from PowerShell would make
this wrapper re-implement its authorization and post-verification state machine in a
second language, which is exactly the duplication this split avoids.

Do not perform a download as part of validation. Model acquisition is a separate,
explicitly authorized operation.

## 7. Initial installation on a new host

```powershell
# 1. Verify prerequisites, manifest, disk, volume, and (optionally) import verified sources
.\scripts\Initialize-OjuForgeModelStorage.ps1 `
    -SourceDirectory 'D:\transfer\qwen2.5-7B-Instruct-GGUF' `
    -ReportPath 'oju-model-readiness.json'
```

The bootstrap checks Docker connectivity, the Linux container backend, architecture,
free space, manifest validity and volume presence; creates the volume only when
authorized and missing; then delegates import/verification to the provisioning script.
It reports `inference_started: false` and never starts a service.

### Providing source paths per platform

| Host                          | Path form                                 | Mounted by the helper container as       |
| ----------------------------- | ----------------------------------------- | ---------------------------------------- |
| Windows (WSL2/Docker Desktop) | `C:\Users\me\models\…` or `D:\transfer\…` | `/src:ro` (Docker Desktop translates it) |
| Linux                         | `/srv/models/…` or `/mnt/nas/…`           | `/src:ro`                                |

No drive letter is assumed anywhere: the source path is passed through verbatim, and
the engine treats paths opaquely.

## 8. Verify an existing install

```powershell
.\scripts\Provision-LlamaCppModels.ps1 -Mode Verify -DockerVolume oju-llama-cpp-models -CheckGguf
```

`-CheckGguf` additionally parses each shard's GGUF header and asserts `split.count`,
the `split.no` sequence, the declared and parsed tensor totals, and the architecture of
shard 0. For the current model that is `split.no` 0/1, `split.count` 2, 339 tensors and
`qwen2`.

## 9. Offline transfer to another system

```powershell
# On the source host - produce a verified bundle
.\scripts\Provision-LlamaCppModels.ps1 -Mode Export -DockerVolume oju-llama-cpp-models `
    -BundleDirectory 'E:\bundle'

# Copy E:\bundle to the target (external disk, SMB share, rsync - any method)
# On the target host - import into a fresh volume
.\scripts\Provision-LlamaCppModels.ps1 -Mode Import -DockerVolume oju-llama-cpp-models `
    -SourceDirectory '/mnt/usb/bundle/qwen2.5-7B-Instruct-GGUF'
```

The bundle contains the artifacts, a `SHA256SUMS` file and a `MANIFEST.json` carrying
the upstream revision and digests, so provenance travels with the bytes. The importing
host verifies against its own copy of the canonical manifest, not the bundle's claims.

Neither the Docker Desktop virtual disk nor Docker's internal volume directory is ever
transferred.

## 10. Corruption recovery

```powershell
# Identify
.\scripts\Provision-LlamaCppModels.ps1 -Mode Verify -DockerVolume oju-llama-cpp-models
# Repair only the damaged artifact from a verified source
.\scripts\Provision-LlamaCppModels.ps1 -Mode Repair -DockerVolume oju-llama-cpp-models `
    -SourceDirectory 'D:\transfer\qwen2.5-7B-Instruct-GGUF'
```

`Repair` without a verified `-SourceDirectory` and without `-AllowDownload` changes
nothing and exits 8.

## 11. Model updates and rollback

1. Add the new revision as a new artifact set in the manifest (or a new `model_id`).
2. Provision it into its own `model_directory`; the old one is left in place.
3. Point `LLAMA_CPP_MODEL` (`entry_point`) at the new first shard.
4. Roll back by pointing `LLAMA_CPP_MODEL` back; the previous files are still
   verified and present.

Because provisioning never deletes, rollback needs no re-download. Retire old
revisions only by an explicit, separately authorized cleanup.

## 12. Backup strategy

**A Docker volume is persistent, not a backup.** It survives container recreation and
`docker compose down`, but it is destroyed by `docker volume rm`, by resetting Docker
Desktop, and it does not protect against host disk failure.

- Persistent storage may still physically reside on the host's **system drive**; in
  Docker Desktop/WSL2 the volume lives inside the WSL2 virtual disk. Moving it is a
  host-level concern, not something this workflow changes.
- The authoritative backup is the **verified host copy plus an exported bundle**
  (`-Mode Export`) stored off-host.
- Restoring = `-Mode Import` from the bundle, then `-Mode Verify`.

## 13. Docker volume lifecycle

| Action                                       | Effect on models        |
| -------------------------------------------- | ----------------------- |
| `docker compose up/down`, container recreate | preserved               |
| `docker compose down -v`                     | **destroys the volume** |
| `docker volume rm oju-llama-cpp-models`      | **destroys the volume** |
| Docker Desktop factory reset / WSL reinstall | **destroys the volume** |

After any of the destructive cases, re-run the bootstrap or `-Mode Import`.

## 14. Troubleshooting

| Symptom                         | Cause                                  | Action                                                            |
| ------------------------------- | -------------------------------------- | ----------------------------------------------------------------- |
| exit 3                          | Manifest invalid or revision not a SHA | Read the `[error]` line; fix the manifest                         |
| exit 4                          | Source shard missing                   | Check `-SourceDirectory`; both shards are required                |
| exit 5                          | Size/SHA mismatch                      | `-Mode Verify` per artifact; use `-Repair` from a verified source |
| exit 6                          | Concurrent run                         | Wait, or remove a stale lock dir if that run is dead              |
| exit 7                          | Docker unreachable                     | Start the engine; re-check `docker info`                          |
| exit 8                          | Download requested but unsupported     | Acquire via `scripts/fetch-qwen-gguf.py`, then `-Mode Import`     |
| exit 9                          | Not enough free space                  | Free space at the destination, or move the volume                 |
| `llama-cpp` exits at start      | Volume empty or wrong path             | `-Mode Verify -DockerVolume oju-llama-cpp-models`                 |
| Model not readable in container | Ownership/permissions in volume        | Check the `readable` check in the readiness report                |

## 15. Security and permissions

- Artifacts are read-only at runtime (`/models:ro`); the inference container is
  `read_only`, `cap_drop: [ALL]`, `no-new-privileges`, with no published ports and only
  the private `inference` / `agent-inference` networks.
- The provisioning helper container has **no network** (`--network none`) and exists
  only to move bytes.
- Logs and reports record paths, sizes and digests — never credentials or tokens.
- A non-root runtime UID must be able to read the volume; the provisioning run reports
  `readable: true/false` rather than assuming success.

## 16. GPU / runtime qualification handoff

Provisioning ends at **`READY_FOR_RUNTIME_AUTHORIZATION`**. It proves the bytes are
present, complete and consistent; it says nothing about inference.

Runtime qualification is separate and requires its own authorization:

1. Start only the llama.cpp service (`--no-deps`, no other service recreated).
2. Confirm the image digest and CUDA runtime.
3. Confirm the model loads from both shards.
4. `GET /v1/models`, then `POST /v1/chat/completions`.
5. Verify structured JSON output and provenance.
6. Record latency, GPU VRAM, host RAM and swap.
7. Compare against Ollama sequentially.
8. Confirm the existing services stayed healthy.

The application side of steps 4-7 is implemented and deterministically tested:
`LlamaCppAdapter.generate_training` (`app/inference_providers/llama_cpp_adapter.py`)
speaks `POST /v1/chat/completions` with `response_format=json_schema`, validates every
stage against the shared application schemas and returns the same `TrainingGeneration`
the Ollama workflow returns (`tests/test_llama_cpp_training_generation.py`). What those
tests prove is the contract against a mocked server - **not** that the pinned llama.cpp
build accepts this request shape. Only a live run establishes that.

Do not enable `LLAMA_CPP_ENABLED=true` until that includes explicit runtime
authorization. Strict end-to-end inference exclusivity remains BLOCKED under
ADR-OVF-003.

### Container readiness and served model identity (configured, not yet run)

- **Health check.** The overlay probes `GET http://127.0.0.1:8080/health` with
  `curl`. Evidence for this choice: the pinned image
  `ghcr.io/ggml-org/llama.cpp@sha256:ba7080b8…` is the **Ubuntu-based `cuda`
  variant** (its config blob declares `FROM docker.io/library/ubuntu:24.04`, 13
  layers, ~2.6 GB) and inherits `curl` from the llama.cpp base image, so no shell is
  assumed and nothing is installed. The previous probe
  (`/llama.cpp/llama-server --help`) was wrong twice: the binary lives at
  `/app/llama-server` and `--help` exits non-zero, so it could never report healthy.
  `/health` answers 503 while the model loads, so it signals real serving readiness;
  `start_period: 180s` absorbs model load and CUDA init.
  `scripts/verify_llamacpp_compose.py` asserts this contract.
- **Served model id.** llama.cpp otherwise advertises a name it derives itself, which
  is not the identity the OJU adapter validates against `LLAMA_CPP_MODEL` on
  `/v1/models`. The overlay therefore passes
  `--alias ${LLAMA_CPP_MODEL}`. The alias is a **name only**: it never replaces
  `LLAMA_CPP_MODEL_DIGEST`, which stays the first-shard SHA-256, and both shards
  remain independently verified through the provisioning manifest.
- **Not yet proven.** Neither the `/health` route nor JSON-schema acceptance has been
  observed on the running pinned build. Both are first steps of authorized
  qualification (`scripts/qualify_llamacpp_runtime.py`).
