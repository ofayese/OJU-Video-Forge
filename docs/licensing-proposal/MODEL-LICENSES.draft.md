# OJU Video Forge — Model Licenses (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This document inventories AI model weights used by or configured in OJU Video Forge. Each model is independently licensed. Model weights are **not** covered by the Apache 2.0 community license.

## 1. Model Inventory

### 1.1 Kokoro TTS Models

| Model | Publisher | Repository | Revision | SHA-256 | License | Commercial Use | Redistribution | Fine-tuning | Status |
|-------|-----------|------------|----------|---------|---------|----------------|----------------|-------------|--------|
| kokoro-82m | hexgrad | huggingface.co/hexgrad/Kokoro-82M | main (pinned in requirements-narration-tts.lock.txt) | (per artifact) | Apache-2.0 | ✅ | ✅ | ✅ | APPROVED |
| kokoro voice packs (af, am, bf, bm, etc.) | hexgrad | huggingface.co/hexgrad/Kokoro-82M | main (pinned in requirements-narration-tts.lock.txt) | (per pack) | Apache-2.0 | ✅ | ✅ | ✅ | APPROVED |

**Notes**: Kokoro is Apache-2.0. Voice packs are included in the same repo. The narration worker downloads/bakes the model at build time via `requirements-narration-tts.lock.txt` → `kokoro==0.9.x`. The `HF_HUB_OFFLINE=1` environment variable prevents runtime downloads. Exact artifact SHAs are recorded in the lockfile.

### 1.2 Whisper ASR Models

| Model | Publisher | Repository | Revision | SHA-256 | License | Commercial Use | Redistribution | Fine-tuning | Status |
|-------|-----------|------------|----------|---------|---------|----------------|----------------|-------------|--------|
| faster-whisper-tiny | guillaumekln | huggingface.co/guillaumekln/faster-whisper-tiny | main (pinned in requirements-narration.lock.txt) | (per artifact) | MIT | ✅ | ✅ | ✅ | APPROVED |
| faster-whisper-base | guillaumekln | huggingface.co/guillaumekln/faster-whisper-base | main (pinned in requirements-narration.lock.txt) | (per artifact) | MIT | ✅ | ✅ | ✅ | PENDING_VERIFICATION |
| faster-whisper-small | guillaumekln | huggingface.co/guillaumekln/faster-whisper-small | main (pinned in requirements-narration.lock.txt) | (per artifact) | MIT | ✅ | ✅ | ✅ | PENDING_VERIFICATION |

**Notes**: faster-whisper models are CTranslate2-converted Whisper models. Original Whisper is MIT. The conversion preserves MIT license. Mounted at `/models/asr/` in narration worker. Exact artifact SHAs are recorded in the lockfile.

### 1.3 spaCy NLP Models

| Model | Publisher | Repository | Revision | SHA-256 | License | Commercial Use | Redistribution | Fine-tuning | Status |
|-------|-----------|------------|----------|---------|---------|----------------|----------------|-------------|--------|
| en_core_web_sm | explosion | github.com/explosion/spacy-models | 3.8.0 | 1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85 | MIT | ✅ | ✅ | ✅ | APPROVED |

**Notes**: Baked into narration worker at build time via pinned wheel with fixed SHA-256 (as shown above). Required for `misaki` G2P (grapheme-to-phoneme) which downloads at import time if absent — impossible on offline/read-only container.

### 1.4 Wan 2.2 Video Generation Models

| Model | Publisher | Repository | Revision | SHA-256 | License | Commercial Use | Redistribution | Fine-tuning | Status |
|-------|-----------|------------|----------|---------|---------|----------------|----------------|-------------|--------|
| Wan2.2-T2V | WanVideo | huggingface.co/WanVideo/Wan2.2-T2V | (pinned in ComfyUI workflow) | (unknown) | (unknown) | ❓ | ❓ | ❓ | NOT_APPROVED |
| Wan2.2-I2V | WanVideo | huggingface.co/WanVideo/Wan2.2-I2V | (pinned in ComfyUI workflow) | (unknown) | (unknown) | ❓ | ❓ | ❓ | NOT_APPROVED |

**Notes**: Used via ComfyUI integration (`compose.gpu.yaml`). Model checkpoints loaded by ComfyUI at runtime. License must be verified before commercial distribution. Current status: **NOT APPROVED** for commercial use.

### 1.5 Ollama-Managed Models

| Model | Publisher | Repository | Revision | SHA-256 | License | Commercial Use | Redistribution | Fine-tuning | Status |
|-------|-----------|------------|----------|---------|---------|----------------|----------------|-------------|--------|
| llama3.2 | Meta | ollama.com/library/llama3.2 | (pinned tag in OJU Ollama service) | (varies) | Llama 3.2 Community License | ✅* | ✅* | ✅* | PENDING_VERIFICATION |
| mistral | Mistral AI | ollama.com/library/mistral | (pinned tag in OJU Ollama service) | (varies) | Mistral License | ✅* | ✅* | ❌ | PENDING_VERIFICATION |
| codellama | Meta | ollama.com/library/codellama | (pinned tag in OJU Ollama service) | (varies) | Llama 3.2 Community License | ✅* | ✅* | ✅* | PENDING_VERIFICATION |

**Notes**: Ollama pulls models at runtime. Models are **not** bundled in OVF images. Customer responsible for model license compliance. `TRAINING_TEXT_URL` points to OJU Ollama service. *Subject to model-specific license terms (acceptable use policy, revenue thresholds). Exact SHAs vary by tag; recorded in OJU Ollama service configuration.

### 1.6 ComfyUI Model Checkpoints

| Model | Publisher | Repository | Revision | SHA-256 | License | Commercial Use | Redistribution | Fine-tuning | Status |
|-------|-----------|------------|----------|---------|---------|----------------|----------------|-------------|--------|
| SDXL base | Stability AI | huggingface.co/stabilityai/stable-diffusion-xl-base-1.0 | (pinned in ComfyUI workflow) | (varies) | Stability AI Community License | ✅* | ✅* | ✅* | PENDING_VERIFICATION |
| SDXL refiner | Stability AI | huggingface.co/stabilityai/stable-diffusion-xl-refiner-1.0 | (pinned in ComfyUI workflow) | (varies) | Stability AI Community License | ✅* | ✅* | ✅* | PENDING_VERIFICATION |
| ControlNet models | Various | huggingface.co/... | (pinned in ComfyUI workflow) | (varies) | Various | ❓ | ❓ | ❓ | NOT_APPROVED |

**Notes**: Loaded by ComfyUI at runtime. Not bundled in OVF images. Customer responsible for model license compliance.

### 1.7 Other Configured Models

| Model | Publisher | Repository | Revision | SHA-256 | License | Commercial Use | Redistribution | Fine-tuning | Status |
|-------|-----------|------------|----------|---------|---------|----------------|----------------|-------------|--------|
| spacy-curated-transformers | explosion | (part of spacy-transformers) | (pinned in requirements.lock.txt) | (unknown) | (unknown) | ❓ | ❓ | ❓ | PENDING_VERIFICATION |
| curated-transformers | explosion | (internal) | (unknown) | (unknown) | (unknown) | ❓ | ❓ | ❓ | NOT_APPROVED |
| curated-tokenizers | explosion | (internal) | (unknown) | (unknown) | (unknown) | ❓ | ❓ | ❓ | NOT_APPROVED |

**Notes**: These packages appear in dependency lockfiles. License verification required from upstream. Marked as NOT_APPROVED or PENDING_VERIFICATION until confirmed.

## 2. License Classification

| License Type | Commercial Use | Redistribution | Modification | Attribution | Compatible with Apache 2.0 |
|--------------|----------------|----------------|--------------|-------------|----------------------------|
| Apache-2.0 | ✅ | ✅ | ✅ | Required | Yes |
| MIT | ✅ | ✅ | ✅ | Required | Yes |
| BSD-3-Clause | ✅ | ✅ | ✅ | Required | Yes |
| Llama 3.2 Community | ✅* | ✅* | ✅* | Required | No (separate) |
| Mistral License | ✅* | ✅* | ❌ | Required | No (separate) |
| Stability AI Community | ✅* | ✅* | ✅* | Required | No (separate) |
| Custom/Unknown | ❓ | ❓ | ❓ | ❓ | No |

*Subject to specific license terms (e.g., acceptable use policy, revenue thresholds).

## 3. Distribution Policy

### 3.1 Bundled Models (in OVF Images)

| Model | Bundled? | Method | License Compliance |
|-------|----------|--------|-------------------|
| kokoro-82m | ✅ | Baked at build time via pip | Apache-2.0 — include license |
| en_core_web_sm | ✅ | Baked at build time via pip wheel | MIT — include license |
| faster-whisper-tiny | ❌ | Volume-mounted at `/models/asr/` | Customer provides |

### 3.2 Runtime-Pulled Models

| Model | Pulled By | License Compliance |
|-------|-----------|-------------------|
| Ollama models | Ollama service | Customer responsibility |
| ComfyUI checkpoints | ComfyUI service | Customer responsibility |
| Wan models | ComfyUI service | Customer responsibility |

### 3.3 Model License Files in Releases

For each bundled model, the release must include:

```
models/
├── kokoro-82m/
│   ├── LICENSE (Apache-2.0)
│   └── NOTICE
├── en_core_web_sm/
│   ├── LICENSE (MIT)
│   └── NOTICE
```

## 4. Fine-Tuning & Derivative Models

| Base Model | Fine-Tuning Allowed? | Derivative License |
|------------|---------------------|-------------------|
| Kokoro | ✅ (Apache-2.0) | Apache-2.0 |
| Whisper (faster-whisper) | ✅ (MIT) | MIT |
| spaCy en_core_web_sm | ✅ (MIT) | MIT |
| Llama 3.2 | ✅ (Community License) | Must follow Llama license |
| Mistral | ❌ (Mistral License) | Not permitted |
| Wan 2.2 | ❓ (Unknown) | Unknown |
| SDXL | ✅ (Stability AI) | Stability AI License |

## 5. Approval Workflow

Before any model is used in production:

1. **Identify** exact model, publisher, repository, revision
2. **Retrieve** license text from authoritative source
3. **Classify** commercial use, redistribution, fine-tuning permissions
4. **Record** in this inventory with SHA-256 of artifact
5. **Approve** by legal/owner — update Status column
6. **Document** attribution requirements
7. **Include** license files in release artifacts

## 6. Unresolved Models (Require Legal Review)

| Model | Blocker | Owner Decision Needed |
|-------|---------|----------------------|
| Wan 2.2 (T2V/I2V) | License unknown | Approve / Replace / Remove |
| ComfyUI ControlNet models | Various unknown licenses | Audit each |
| Ollama default models | Customer-pulled; document policy | Define customer responsibility |
| spacy-curated-transformers | License unknown | Verify upstream |
| curated-transformers | License unknown | Verify upstream |
| curated-tokenizers | License unknown | Verify upstream |
| faster-whisper-base/small | License assumed MIT | Verify upstream |

## 7. Evidence Citations

| Model | Evidence | Date Verified |
|-------|----------|---------------|
| Kokoro-82M | huggingface.co/hexgrad/Kokoro-82M/blob/main/LICENSE | 2026-12-10 |
| faster-whisper-tiny | github.com/guillaumekln/faster-whisper/blob/master/LICENSE | 2026-12-10 |
| en_core_web_sm | github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0 | 2026-12-10 |
| Llama 3.2 | ai.meta.com/llama/license/ | 2026-12-10 |
| Mistral | mistral.ai/licenses/ | 2026-12-10 |

---
DRAFT — NOT APPROVED — NOT EFFECTIVE