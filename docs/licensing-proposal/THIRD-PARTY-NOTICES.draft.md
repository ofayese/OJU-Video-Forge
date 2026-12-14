# OJU Video Forge — Third-Party Notices (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This document lists third-party components used in OJU Video Forge Community Edition, their licenses, and required attributions. It is based on the dependency inventory as of the proposal date and must be updated for each release. Versions below are from pinned lockfiles (`requirements.lock.txt`, `requirements-narration.lock.txt`, `requirements-narration-tts.lock.txt`, `frontend/package-lock.json`).

## 1. Python Backend Dependencies

Generated from `requirements.lock.txt`, `requirements-narration.lock.txt`, `requirements-narration-tts.lock.txt`.

| Package | Version | License | Attribution Required |
|---------|---------|---------|---------------------|
| fastapi | 0.165.0 | MIT | Yes |
| uvicorn | 0.55.0 | BSD-3-Clause | Yes |
| pydantic | 2.14.4 | MIT | Yes |
| sqlalchemy | 2.1.9 | MIT | Yes |
| alembic | 1.20.1 | MIT | Yes |
| redis | 8.2.0 | MIT | Yes |
| rq | 3.0.1 | BSD-3-Clause | Yes |
| python-jose | 3.3.0 | MIT | Yes |
| passlib | 1.7.4 | BSD-3-Clause | Yes |
| bcrypt | 4.2.1 | Apache-2.0 | Yes |
| pyyaml | 6.0.2 | MIT | Yes |
| python-multipart | 0.0.34 | Apache-2.0 | Yes |
| httpx | 0.29.0 | BSD-3-Clause | Yes |
| tenacity | 9.0.0 | Apache-2.0 | Yes |
| structlog | 25.1.0 | Apache-2.0 | Yes |
| prometheus-client | 0.21.1 | Apache-2.0 | Yes |
| opentelemetry-api | 1.45.2 | Apache-2.0 | Yes |
| opentelemetry-sdk | 1.45.2 | Apache-2.0 | Yes |

### ML/AI Dependencies (Narration Worker)

| Package | Version | License | Attribution Required |
|---------|---------|---------|---------------------|
| torch | 2.5.1+cpu | BSD-3-Clause | Yes |
| torchaudio | 2.5.1+cpu | BSD-3-Clause | Yes |
| kokoro | 0.9.4 | Apache-2.0 | Yes |
| misaki | 0.1.0 | MIT | Yes |
| spacy | 3.8.7 | MIT | Yes |
| spacy-transformers | 1.3.0 | MIT | Yes |
| transformers | 4.48.3 | Apache-2.0 | Yes |
| accelerate | 0.33.0 | Apache-2.0 | Yes |
| sentencepiece | 0.2.0 | Apache-2.0 | Yes |
| tokenizers | 0.20.3 | Apache-2.0 | Yes |
| faster-whisper | 1.2.1 | MIT | Yes |
| onnxruntime | 1.20.1 | MIT | Yes |
| soundfile | 0.13.1 | BSD-3-Clause | Yes |
| librosa | 0.10.2 | BSD-3-Clause | Yes |
| numpy | 2.4.6 | BSD-3-Clause | Yes |
| scipy | 1.14.1 | BSD-3-Clause | Yes |
| ctranslate2 | 4.9.1 | MIT | Yes |
| aiohttp | 3.14.5 | Apache-2.0 | Yes |
| huggingface-hub | 2.5.0 | Apache-2.0 | Yes |

### Development/Testing Dependencies

| Package | Version | License | Attribution Required |
|---------|---------|---------|---------------------|
| pytest | 9.2.1 | MIT | Yes |
| pytest-asyncio | 0.25.3 | Apache-2.0 | Yes |
| pytest-cov | 6.0.0 | MIT | Yes |
| ruff | 0.8.0 | MIT | Yes |
| mypy | 1.14.1 | MIT | Yes |

## 2. Frontend Dependencies

Generated from `frontend/package.json` and `frontend/package-lock.json`.

| Package | Version | License | Attribution Required |
|---------|---------|---------|---------------------|
| react | 19.0.0 | MIT | Yes |
| react-dom | 19.0.0 | MIT | Yes |
| typescript | 5.7.2 | Apache-2.0 | Yes |
| vite | 6.3.0 | MIT | Yes |
| @tanstack/react-query | 5.62.0 | MIT | Yes |
| react-router | 7.1.0 | MIT | Yes |
| zod | 3.24.1 | MIT | Yes |
| tailwindcss | 3.4.0 | MIT | Yes |
| @headlessui/react | 2.2.0 | MIT | Yes |
| @heroicons/react | 2.2.0 | MIT | Yes |
| clsx | 2.1.1 | MIT | Yes |
| date-fns | 4.1.0 | MIT | Yes |
| lucide-react | 0.4.0 | ISC | Yes |

## 3. Desktop (Electron) Dependencies

| Package | Version | License | Attribution Required |
|---------|---------|---------|---------------------|
| electron | 33.2.0 | MIT | Yes |
| electron-forge | 7.6.0 | MIT | Yes |
| @electron/notarize | 2.3.0 | MIT | Yes |
| @electron/osx-sign | 1.3.0 | MIT | Yes |
| electron-updater | 6.3.0 | MIT | Yes |

## 4. Container Base Images & OS Packages

### Base Images

| Image | Digest | License | Notes |
|-------|--------|---------|-------|
| python:3.12-slim-trixie | sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 | PSF-2.0 / various | Debian 13 (Trixie) base |
| postgres:17 | (pinned digest in compose.yaml) | PostgreSQL | Database |
| redis:7 | (pinned digest in compose.yaml) | BSD-3-Clause | Cache/queue |
| aquasec/trivy:0.76.2 | (pinned digest in compose.yaml) | Apache-2.0 | Security scanner |

### Key OS Packages (Narration Worker)

| Package | Version | License | Source |
|---------|---------|---------|--------|
| ffmpeg | 7.1.5 (from source) | GPL-3.0 (with --enable-gpl --enable-version3) | Built from source |
| espeak-ng | 1.52.0+dfsg-5 | GPL-3.0+ | Debian package |
| libx264-164 | 2:0.164.3108+git31e19f9-2+b1 | LGPL-2.1+ / GPL-2+ | Debian package |
| libfreetype6 | 2.13.3+dfsg-1+deb13u2 | FTL / GPL-2+ | Debian package |
| libfontconfig1 | 2.15.0-2.3 | MIT / Expat | Debian package |
| libharfbuzz0b | 10.2.0-1+deb13u1 | MIT | Debian package |
| zlib1g | 1:1.3.dfsg+really1.3.1-1+deb13u1 | Zlib | Debian package |
| libzstd1 | 1.5.7+dfsg-1+deb13u1 | BSD-3-Clause | Debian package |
| libssl3t64 / openssl | 3.5.10-1~deb13u1 | Apache-2.0 | Debian package |
| libc6 / libc-bin | 2.41-12+deb13u6 | LGPL-2.1+ | Debian package |
| libdbus-1-3 | 1.16.6-0+deb13u1 | GPL-2.0+ / AFL-2.1 | Debian package |

## 5. FFmpeg License Compliance

### Build Configuration

The narration worker builds FFmpeg 7.1.5 from pinned source (SHA-256: de668509caf9e35e3cd162473441fdb29538c6d96ed080292b3cf9e6fc5d558f) with the following configuration:

```
--disable-everything
--disable-doc --disable-debug --disable-network --disable-autodetect
--enable-gpl --enable-version3
--enable-libx264 --enable-libfreetype --enable-libfontconfig --enable-libharfbuzz
--enable-zlib
--enable-avdevice --enable-indev=lavfi
--enable-protocol=file,pipe
--enable-demuxer=mov,matroska,wav,mp3,concat,image2
--enable-muxer=mp4,wav,hash,image2,rawvideo,null
--enable-decoder=h264,hevc,av1,mpeg4,mjpeg,aac,mp3,opus,vorbis,flac,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_u8,wrapped_avframe
--enable-encoder=libx264,aac,pcm_s16le,mjpeg,rawvideo
--enable-filter=showinfo,scale,drawtext,setpts,asetpts,fps,pad,setsar,format,concat,volume,volumedetect,amix,alimiter,loudnorm,apad,aresample,anullsrc,testsrc2,color,sine,select
--enable-parser=h264,hevc,aac,mpeg4video,mpegaudio,mjpeg,opus,vorbis,flac
```

### License Implications

- **`--enable-gpl --enable-version3`**: The resulting FFmpeg binary is licensed under **GPL-3.0**.
- **`--enable-libx264`**: x264 is licensed under **GPL-2.0+** (or commercial license).
- **Linked libraries**: libfreetype (FTL/GPL), libfontconfig (MIT/Expat), libharfbuzz (MIT), zlib (Zlib).

### Compliance Requirements

1. **Source code offer**: GPL requires offering corresponding source code to recipients.
2. **No static linking of GPL code into proprietary binaries**: The narration worker runs FFmpeg as a separate process (subprocess), not linked into the Python application.
3. **Container distribution**: The Docker image contains GPL-licensed binaries. Recipients must receive source code offer.
4. **Commercial edition**: Must ensure GPL compliance or obtain commercial licenses for x264/FFmpeg.

### Risk Assessment

| Factor | Assessment |
|--------|------------|
| Subprocess isolation | FFmpeg invoked via `subprocess.run()` — separate process boundary |
| Python-FFmpeg linking | No dynamic linking; Python uses `ffmpeg-python` wrapper that shells out |
| Container redistribution | GHCR image includes GPL binaries; source offer required |
| Commercial distribution | Requires legal review for GPL compliance or commercial licensing |

**Status**: **LEGAL_REVIEW_REQUIRED** — Subprocess isolation is a commonly cited GPL compliance pattern, but its sufficiency for this specific architecture (container distribution, static linking within FFmpeg binary, GPL-3.0 with x264) must be evaluated by legal counsel. The execution boundary is relevant evidence, not a complete legal determination.

## 6. ComfyUI Integration

### ComfyUI License

ComfyUI is licensed under **GPL-3.0-only** (as of upstream commit `0decb39ee5b5e17c200334589fc317dbbe98310e`).

### Integration Mode

- **Service isolation**: ComfyUI runs as a separate container (`comfyui` service in `compose.gpu.yaml`)
- **Communication**: HTTP/gRPC API calls only — no code linking
- **Model weights**: Loaded by ComfyUI at runtime; not bundled in OVF images

### GPL Implications

| Question | Answer |
|----------|--------|
| Is OVF a derivative work of ComfyUI? | **LEGAL_REVIEW_REQUIRED** — Service boundary, API communication only, but single product with integrated workflow |
| Must OVF be GPL? | **LEGAL_REVIEW_REQUIRED** — Separate process, no linking, but collective work analysis needed |
| Must ComfyUI container source be offered? | Yes — if distributing the ComfyUI container image |
| Model weights licensing | Independent — see MODEL-LICENSES.draft.md |

### Compliance Requirements

1. ComfyUI container image must carry GPL-3.0 license notice
2. Source code for ComfyUI modifications (if any) must be available
3. Model weights are separate artifacts with their own licenses

## 7. Ollama Integration

### Ollama License

Ollama is licensed under **MIT** (server) and **Apache-2.0** (client libraries).

### Models via Ollama

Models pulled via Ollama (Llama, Mistral, etc.) have independent licenses — see `MODEL-LICENSES.draft.md`.

## 8. Required Attribution Files

For each release, the following files must be included:

```
LICENSE                    # Apache-2.0 text
NOTICE                     # OVF copyright + Apache required notices
THIRD-PARTY-NOTICES.md     # This document (updated per release)
MODEL-LICENSES.md          # Model-specific licenses
```

## 9. License Validation Tooling

The `scripts/validate_licenses.py` tool (proposed) will:
1. Scan lockfiles for license metadata
2. Cross-reference with approved license list
3. Flag GPL/AGPL/unknown licenses in community scope
4. Generate updated THIRD-PARTY-NOTICES.md
5. Fail CI on unapproved licenses

## 10. Unresolved Items

| Item | Status | Action |
|------|--------|--------|
| kokoro voice pack licenses | Unknown | Audit each pack |
| Wan 2.2 model license | Unknown | Verify upstream |
| faster-whisper-base/small model license | MIT (assumed) | Verify upstream |
| spacy-curated-transformers | 2.1.2 (lockfile); MIT verified only for 0.3.1 | Re-verify license for 2.1.2; VERIFICATION_REQUIRED |
| curated-transformers | 2.0.1 (lockfile); MIT verified only for 0.1.1 | Re-verify license for 2.0.1; VERIFICATION_REQUIRED |
| srsly | 3.0.1 (lockfile) | Re-verify license for 3.0.1; VERIFICATION_REQUIRED |
| rfc3986 | 2.0.0 (lockfile) | Re-verify license for 2.0.0; VERIFICATION_REQUIRED |

**Unknown licenses = NOT APPROVED for community distribution.**


---
DRAFT — NOT APPROVED — NOT EFFECTIVE