# GGUF Qwen2.5-7B-Instruct Q4_K_M — Acquisition Manifest

**Status:** ARTIFACTS ACQUIRED AND VERIFIED. Model **NOT QUALIFIED** — see
"Remaining blockers". Download completion is not model qualification.

- **Observed:** 2026-11-23, ERE workstation (Windows 11, x64)
- **Repository checkpoint:** `fcb8272147970c1a2b7a7cf0ce8deeef26328d5b`
- **Evidence class:** direct local hash + upstream metadata comparison, plus
  non-destructive GGUF structural parse. This is **not** an inference or
  llama.cpp runtime acceptance and **not** a browser acceptance.

## 1. Source identity (pinned)

| Field                | Value                                                                      |
| -------------------- | -------------------------------------------------------------------------- |
| Repository           | `Qwen/Qwen2.5-7B-Instruct-GGUF`                                            |
| Revision (immutable) | `bb5d59e06d9551d752d08b292a50eb208b07ab1f`                                 |
| License              | Apache-2.0 (`LICENSE`, 11,343 bytes, HTTP 200 at the pinned revision)      |
| Base model           | `Qwen/Qwen2.5-7B-Instruct` (README front-matter)                           |
| Quantization         | Q4_K_M (`general.file_type` = 15, `general.quantization_version` = 2)      |
| Gated / private      | No / No                                                                    |

Never use `main` as the source identity: `main` is a moving ref and a later force-push
or re-upload would silently change the artifact.

## 2. Artifacts

|                            | Shard 1                                                                                                         | Shard 2                                                                                                         |
| -------------------------- | --------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Canonical filename         | `qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf`                                                                | `qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf`                                                                |
| Exact size (bytes)         | 3993201344                                                                                                      | 689872288                                                                                                       |
| SHA-256 (local)            | `dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db`                                              | `539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a`                                              |
| Upstream LFS OID           | `dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db`                                              | `539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a`                                              |
| Local absolute path        | `C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF\qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf` | `C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF\qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf` |
| `split.no` / `split.count` | 0 / 2                                                                                                           | 1 / 2                                                                                                           |
| Tensors in shard           | 280                                                                                                             | 59                                                                                                              |
| GGUF version               | 3                                                                                                               | 3                                                                                                               |
| Countersigned conclusion   | SHA-256 match = **PASS**                                                                                        | SHA-256 match = **PASS**                                                                                        |

Total on disk: 4,683,073,632 bytes (2 shards), both under one revision.

### Upstream integrity reference

Two independent upstream sources agree, so the hash above is not merely a value
copied from a local script:

1. HTTP `HEAD` on `/resolve/<rev>/<file>` → `X-Linked-Size` and `X-Linked-Etag`
   (quoted LFS SHA-256).
2. `GET /api/models/<repo>/tree/<rev>?recursive=true` → `lfs.oid` and `lfs.size`.

The HF API `siblings[].lfs.oid` field returned `null` for these files in
`huggingface_hub` 2.4.0; the `tree` endpoint and the resolve header both carry the
OID, so the null is an API-shape gap, not a missing checksum.

## 3. Download method and recovery result

- **Original partial:** shard 1 existed as a **plain destination file of 2,621,816,832
  bytes** — an interrupted **HTTP range download partial**, _not_ a Hugging Face
  cache entry. Evidence: no `models--Qwen--Qwen2.5-7B-Instruct-GGUF` directory and no
  `*.incomplete` blob exist under `%USERPROFILE%\.cache\huggingface\hub`, and the only
  Xet staging path there belongs to an unrelated Systran ASR pull (2026-11-09).
- **Bytes reused:** **yes.** The recovery resumed shard 1 at byte `2621816832` with a
  `Range:` request and appended 1,371,384,512 bytes. Its recovery log
  (`.qwen-fetch.log`) records `requesting from byte 2621816832`, the final size
  `3993201344`, and `ALL_VERIFIED=True`.
- **Final method:** `scripts/fetch-qwen-gguf.py` — resumable HTTP Range acquisition
  pinned to `bb5d59e0…`, which refuses `200 OK` on a continued transfer rather than
  overwriting existing data, and retries from the new on-disk offset.
- **Not used:** `huggingface_hub.hf_hub_download()`. It does not resume an arbitrary
  incomplete file that already sits under the final filename, so invoking it would
  have restarted from zero and discarded 2.4 GB of valid bytes.
- **Concurrency:** single sequential transfer, one shard at a time; no second
  transfer of the same artifact was started.

Prefix fidelity was independently checked with a range probe (`Range: bytes=0-0` →
`206`, `Accept-Ranges: bytes`) and full-file hashing, so the retained prefix belongs
to the pinned revision and not to a different one.

## 4. Verification outcome

- [x] Exact byte size matches upstream `lfs.size` for both shards.
- [x] Local SHA-256 matches upstream LFS OID for both shards.
- [x] Both shards carry compatible `split.count` = 2 from the same revision.
- [x] Canonical filenames preserved (no renaming, no `.part` residual).
- [x] GGUF structure parsed: magic `GGUF`, version 3, all metadata KVs and the full
      tensor-info table parse without desync.
- [x] **No truncation:** every declared tensor's byte extent — computed from dims and
      the GGML block size for its type — fits inside the file; the highest extent ends
      at 3,993,201,342 / 3,993,201,344 and 689,872,279 / 689,872,288. (A tensor-info
      table alone still parses on a truncated file, so bounds are checked explicitly.)
- [x] Split consistency: 280 + 59 = 339 tensors, equal to `split.tensors.count`, with
      zero tensor names shared between shards; `general.architecture` = `qwen2`.
- [ ] Mixed-revision evidence: rejected _by hash_ — both files match the OID set
      published at `bb5d59e0…`; no per-file revision pointer exists on disk to inspect.

## 5. Intended deployment

- **llama.cpp path for shard 1:** `/models/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf`
  served from a **read-only host bind mount** of
  `C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF`
  (`LLAMA_CPP_MODEL_DIR` -> `/models`). Both shards are visible side by side.
- llama.cpp shard-layout naming means the served path must be the `-00001-of-00002`
  file; shard 2 must sit **beside** it, resolved by the split metadata. The overlay
  default `LLAMA_CPP_MODEL` has been set to the shard-1 filename accordingly.
- `LLAMA_CPP_MODEL_DIGEST` must carry the shard-1 SHA-256
  `dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db`.

### Digest semantics (documented meaning)

`LLAMA_CPP_MODEL_DIGEST` identifies the **entry-point artifact only** - the first
shard of a two-shard GGUF. It is **not** a checksum of the complete model: no
single SHA-256 can describe two independent files. The pair is complete only when
both shards verify:

| Artifact | SHA-256 | Verified by |
| --- | --- | --- |
| `qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf` | `dfce12e3…90580db` | `config/models/llama-cpp-models.yaml`, imported by the provisioning engine |
| `qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf` | `539cf93f…9df3d72a` | same manifest entry (`split.count: 2`) |

Shard 2 is therefore never unverified: it is independently pinned and checked at
provisioning time and by `-Mode Verify`. Reviewers comparing a provenance record
should read `model_digest` as "the file llama.cpp was told to load", and should
treat `model` (a filename) and `endpoint_sha256` (transport identity) as separate
values - neither substitutes for artifact verification.

### Measured resource envelope (2026-11-23, before any start)

| Resource | Value |
| --- | --- |
| Windows RAM | 32,133 MB total, 14,033 MB free |
| Docker VM (WSL2) RAM | **4,860 MB total**, ~3,236 MB available |
| Docker `MemTotal` (engine) | 5,097,078,784 B (~4,860 MB), `SwapLimit=true` |
| Linux swap | 59,072 MB total, 54,617 MB free |
| GPU | RTX 5070 Ti, 16,303 MiB total, **715 MiB used**, 15,281 MiB free |
| Active render/inference jobs | none (`video` and `gpu` RQ queues both length 0) |
| OJU container RAM in use | ~730 MB total (ollama 382, comfyui 85, render-worker 55, others small) |

**Why `--n-gpu-layers 30` and not 99.** The model is 4.68 GB on disk. The GPU has
ample VRAM (15.3 GiB free) for full offload, but the **CPU-side RAM is the binding
constraint**: the Docker VM has only ~3.2 GB available and Ollama alone holds ~382 MB.
Full offload still needs the mmap'd shard pages plus a KV cache resident. 30 layers
keeps a defensible margin inside the 3,584 MB limit for a single request at ctx 4096.
This is a deliberate conservative first-run setting to be raised only after measuring
actual usage.

### Service-scoped startup command (authorization required)

```powershell
$env:LLAMA_CPP_MODEL_DIR = 'C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF'
docker compose --env-file .env.development.example --profile gpu `
  -f compose.yaml -f compose.dev.yaml -f compose.llamacpp.yaml `
  up -d --no-deps llama-cpp
```

`--no-deps` is essential: it prevents recreation or restart of any existing OJU
service. This command has **not** been run.

## 6. Remaining blockers (not cleared by this manifest)

1. ~~Volume unpopulated.~~ **Resolved by storage strategy Option A.** The
   `oju-llama-cpp-models` named volume existed but was **empty**: nothing in the
   overlay ever populated it, so a `volume:` mount would have handed llama.cpp an
   empty `/models` and it would have failed closed. The overlay now uses a
   **read-only host bind mount** of the verified directory
   (`${LLAMA_CPP_MODEL_DIR}` -> `/models`), which avoids copying ~4.36 GiB and has
   no second copy to drift out of sync. The named volume was removed from the
   overlay so the two storage methods cannot shadow each other.
2. **Not started / not qualified.** No llama.cpp container has been run against these
   files. Inference, context length, tokenizer behaviour and GPU offload are
   **NOT TESTED**.
3. **GPU memory / host memory.** Measured 2026-11-23: RTX 5070 Ti, 16,303 MiB total,
   715 MiB used, 15,281 MiB free. The Docker Desktop WSL2 VM exposes only
   **4,860 MB total with ~3,236 MB available**, so the overlay's previous
   `mem_limit: 8g` exceeded the VM and could never be admitted; it is now
   `LLAMA_CPP_MEM_LIMIT=3584m`. `--n-gpu-layers` default was lowered from 99 to 30
   because the VM prompt cache and shard buffer share the same constrained memory.
4. **Overlay not yet in the default config.** `LLAMA_CPP_ENABLED` resolves to `false`;
   enabling llama.cpp requires the overlay _and_ `TRAINING_TEXT_PROVIDER=llama_cpp`.
5. **Image digest was invalid.** The previously pinned
   `server-cuda@sha256:f46a7938...` does not exist on ghcr.io (`manifest
   verification failed`), so the container could never be pulled. Repinned to the
   real amd64 manifest digest
   `ghcr.io/ggml-org/llama.cpp@sha256:ba7080b8221d35babe97e94b5adb3bbd3cca17d432aca5e3ba8d965e272c3f7c`.
6. **Compose env templates** now declare the `LLAMA_CPP_*` keys in all three root
   templates (`.env.example`, `.env.development.example`, `.env.production.example`),
   so `scripts/validate_repository.py` passes. The overlay default `LLAMA_CPP_MODEL`
   was corrected to the shard-1 filename: the previous default
   `qwen2.5-7b-instruct-q4_k_m.gguf` names no file that exists at the pinned revision
   and would have made llama.cpp fail closed.

## 7. Reproduction

```powershell
# upstream identity + LFS OIDs (writes nothing)
python scripts\_upstream_meta.py
python scripts\_upstream_lfs.py
# local hashes
Get-FileHash -LiteralPath '<shard>' -Algorithm SHA256
# non-destructive structure + truncation bounds
python scripts\inspect-qwen-gguf.py
python scripts\_gguf_bounds.py
# overlay contract (never starts a container)
python scripts\verify_llamacpp_compose.py
```

To resume an interrupted transfer safely, re-run `python scripts\fetch-qwen-gguf.py`;
it continues from the current on-disk length and verifies both shards at the end.
