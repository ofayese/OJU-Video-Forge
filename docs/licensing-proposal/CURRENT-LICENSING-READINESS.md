# OJU Video Forge — Current Licensing Readiness Matrix

**Generated:** 2026-12-12  
**Repository base:** `main @ 98d4d9b7349e44272e66081e0562bcbcadd26ba8`  
**Status:** DRAFT — NOT APPROVED — NOT EFFECTIVE  

This matrix reconciles the dependency versions actually pinned in the committed lockfiles against the license evidence documented in `docs/licensing-proposal/`. Per the Phase 1 directive, prior licensing evidence for older versions is **not** automatically treated as evidence for newer versions.

---

## 1. Python dependency reconciliation

| Package | Lockfile version | Documented/verified version | Evidence status | Disposition |
|---------|-----------------|----------------------------|-----------------|-------------|
| spacy-curated-transformers | 2.1.2 | 0.3.1 (MIT verified) | Evidence for 0.3.1 only | **VERIFICATION_REQUIRED** — lockfile advanced to 2.1.2; MIT evidence was for 0.3.1 |
| curated-transformers | 2.0.1 | 0.1.1 (MIT verified) | Evidence for 0.1.1 only | **VERIFICATION_REQUIRED** — lockfile advanced to 2.0.1; MIT evidence was for 0.1.1 |
| curated-tokenizers | 0.0.10 | 0.0.10 (MIT verified) | Evidence matches lockfile | **VERIFIED_FOR_PROPOSED_USE** |
| srsly | 3.0.1 | 2.5.6 | Evidence for 2.5.6 only | **VERIFICATION_REQUIRED** — lockfile advanced to 3.0.1 |
| rfc3986 | 2.0.0 | 1.5.0 | Evidence for 1.5.0 only | **VERIFICATION_REQUIRED** — lockfile advanced to 2.0.0 |
| torch | 2.15.0+cpu | 2.5.1+cpu (BSD-3-Clause) | Evidence for 2.5.1+cpu only | **VERIFICATION_REQUIRED** — lockfile advanced to 2.15.0+cpu |
| faster-whisper | 1.2.1 | 1.2.1 (MIT) | Matches MODEL-LICENSES | **VERIFIED_FOR_PROPOSED_USE** |
| onnxruntime | 1.32.0 | 1.20.1 (MIT) | Evidence for 1.20.1 only | **VERIFICATION_REQUIRED** — lockfile advanced to 1.32.0 |
| transformers | 5.26.0 | 4.48.3 (Apache-2.0) | Evidence for 4.48.3 only | **VERIFICATION_REQUIRED** — lockfile advanced to 5.26.0 |
| ctranslate2 | 4.9.2 | 4.9.1 (MIT) | Evidence for 4.9.1 only | **VERIFICATION_REQUIRED** — lockfile advanced to 4.9.2 |
| tokenizers | 0.23.3 | 0.20.3 (Apache-2.0) | Evidence for 0.20.3 only | **VERIFICATION_REQUIRED** — lockfile advanced to 0.23.3 |
| sentencepiece | — | 0.2.0 (Apache-2.0) | Not present in the audited Python lockfiles | Historical notice entry only; not a verified current dependency |
| numpy | 2.4.6 | 2.4.6 (BSD-3-Clause) | Matches THIRD-PARTY-NOTICES | **VERIFIED_FOR_PROPOSED_USE** |
| scipy | — | 1.14.1 (BSD-3-Clause) | Not present in the audited Python lockfiles | Historical notice entry only; not a verified current dependency |
| pyyaml | 6.0.4 | 6.0.2 (MIT) | Evidence for 6.0.2 only | **VERIFICATION_REQUIRED** — lockfile advanced to 6.0.4 |
| huggingface-hub | 2.6.0 | 2.5.0 (Apache-2.0) | Evidence for 2.5.0 only | **VERIFICATION_REQUIRED** — lockfile advanced to 2.6.0 |
| kokoro | 0.9.4 | 0.9.x (Apache-2.0) | Matches MODEL-LICENSES | **VERIFIED_FOR_PROPOSED_USE** |
| spacy | 3.8.18 | 3.8.7 (MIT) | Evidence for 3.8.7 only | **VERIFICATION_REQUIRED** — lockfile advanced to 3.8.18 |
| spacy-transformers | — | 1.3.0 (MIT) | Not present in the audited Python lockfiles | Historical notice entry only; not a verified current dependency |
| misaki | 0.9.4 | 0.1.0 (MIT) | Evidence for 0.1.0 only | **VERIFICATION_REQUIRED** — lockfile advanced to 0.9.4 |
| aiohttp | 3.14.5 | 3.14.5 (Apache-2.0) | Matches THIRD-PARTY-NOTICES | **VERIFIED_FOR_PROPOSED_USE** |
| soundfile | 0.14.0 | 0.13.1 (BSD-3-Clause) | Evidence for 0.13.1 only | **VERIFICATION_REQUIRED** — lockfile advanced to 0.14.0 |
| librosa | — | 0.10.2 (BSD-3-Clause) | Not present in the audited Python lockfiles | Historical notice entry only; not a verified current dependency |

*Note: `requirements.lock.txt` and `requirements-narration.lock.txt` were not fully parsed in this audit; the table above reflects `requirements-narration-tts.lock.txt` plus cross-referenced THIRD-PARTY-NOTICES.draft.md. A full `requirements.lock.txt` reconciliation is recommended before release.*

---

## 2. Frontend dependency reconciliation

| Package | package.json | Lockfile | Documented version | Disposition |
|---------|-------------|----------|-------------------|-------------|
| vite | ^8.4.1 | 8.4.1 | 6.3.0 (MIT) | **VERIFICATION_REQUIRED** — lockfile advanced to 8.4.1 |
| @vitejs/plugin-react | ^6.3.1 | 6.3.1 | 6.3.0 | **VERIFICATION_REQUIRED** — lockfile advanced to 6.3.1 |
| react | ^19.0.0 | 19.3.1 | 19.0.0 (MIT) | **VERIFICATION_REQUIRED** — lockfile advanced to 19.3.1 |
| typescript | ^7.0.2 | 7.0.2 | 5.7.2 (Apache-2.0) | **VERIFICATION_REQUIRED** — lockfile advanced to 7.0.2 |

*Note: `frontend/package-lock.json` was partially parsed; a full frontend reconciliation is recommended before release.*

---

## 3. Container / OS package reconciliation

| Component | Version | Documented version | Disposition |
|-----------|---------|-------------------|-------------|
| FFmpeg | 7.1.5 (from source) | 7.1.5 | **VERIFIED_BUILD_CONFIG** — GPL-3.0 with `--enable-gpl --enable-version3 --enable-libx264`; **LEGAL_REVIEW_REQUIRED** for distribution |
| x264 (libx264-dev/libx264-164) | 2:0.164.3108+git31e19f9-2+b1 | same | **LEGAL_REVIEW_REQUIRED** — GPL-2.0+ |
| eSpeak NG | 1.52.0+dfsg-5 | same | **LEGAL_REVIEW_REQUIRED** — GPL-3.0+ |
| ComfyUI | commit 0decb39e | same | **LEGAL_REVIEW_REQUIRED** — GPL-3.0-only, service isolation |
| espeak-ng | 1.52.0+dfsg-5 | same | **LEGAL_REVIEW_REQUIRED** — GPL-3.0+ |

---

## 4. Model weight reconciliation

| Model | Publisher | License | Status | Disposition |
|-------|-----------|---------|--------|-------------|
| Kokoro-82M | hexgrad | Apache-2.0 | APPROVED | **VERIFIED_FOR_PROPOSED_USE** |
| en_core_web_sm | explosion | MIT | APPROVED | **VERIFIED_FOR_PROPOSED_USE** |
| faster-whisper-tiny | guillaumekln | MIT | APPROVED | **VERIFIED_FOR_PROPOSED_USE** |
| faster-whisper-base/small | guillaumekln | MIT (assumed) | PENDING_VERIFICATION | **VERIFICATION_REQUIRED** |
| Wan 2.2 (T2V-A14B / I2V-A14B / TI2V-5B / VAE / UMT5 XXL) | Wan-AI | Apache-2.0 | APPROVED (verified) | **VERIFIED_FOR_PROPOSED_USE** (owner sign-off pending via decision matrix item 7) |
| Llama 3.2 / Mistral / codellama | Meta / Mistral | Llama 3.2 Community / Mistral | PENDING_VERIFICATION | **VERIFICATION_REQUIRED** |
| SDXL base/refiner | Stability AI | Stability AI Community | PENDING_VERIFICATION | **VERIFICATION_REQUIRED** |

---

## 5. Third-party notices / model licenses documentation gaps

| Document | Issue | Required action |
|----------|-------|-----------------|
| `THIRD-PARTY-NOTICES.draft.md` §10 | Lists curated-transformers/curated-tokenizers/spacy-curated-transformers as "Unknown — Verify upstream" | Contradicts MODEL-LICENSES which verified MIT; update to reflect lockfile versions 2.0.1 / 0.0.10 / 2.1.2 and mark 2.0.1/2.1.2 as VERIFICATION_REQUIRED |
| `MODEL-LICENSES.draft.md` §1.7 | References curated-transformers 0.1.1, spacy-curated-transformers 0.3.1 | Update to lockfile versions 2.0.1 / 2.1.2; mark as VERIFICATION_REQUIRED (evidence was for older versions) |
| `LICENSE-INVENTORY.csv` | Docling scope listed as `third-party` but license Apache-2.0 | Consistent; no change |
| `LICENSE-SCOPE.draft.yaml` | `desktop/**` marked community Apache-2.0 but brand assets reserved | Confirm trademark reservation doesn't conflict; document boundary |

---

## 6. Readiness summary

| Area | Readiness | Blocker |
|------|-----------|---------|
| Technical validation (validate_licenses.py --advisory) | READY | None — advisory mode is read-only, no key required |
| Release-gate authorization | READY (technical) | Owner approval record required to activate; not wired to CI |
| Dependency license evidence | PARTIAL | 6 packages need re-verification against newer lockfile versions |
| GPL/copyleft components (FFmpeg, x264, eSpeak NG, ComfyUI) | BLOCKED | LEGAL_REVIEW_REQUIRED before distribution |
| Model weights | PARTIAL | Wan 2.2 verified Apache-2.0; several models pending verification |
| Community Edition Apache-2.0 activation | BLOCKED | Owner approval required (decision matrix item 12) |
| Commercial Edition EULA activation | BLOCKED | No commercial modules implemented; owner approval required |

**Overall classification:** `LICENSING_TECHNICAL_CONTROLS_ACTIVE_LEGAL_APPROVAL_PENDING`

---

## 7. Source of truth

- Lockfiles: `requirements.lock.txt`, `requirements-narration.lock.txt`, `requirements-narration-tts.lock.txt`, `frontend/package-lock.json`
- Licensing docs: `docs/licensing-proposal/` (all DRAFT)
- Validator: `scripts/validate_licenses.py` + `scripts/license_authorization.py`
- Owner decision package: `docs/licensing-proposal/OWNER-DECISION-PACKAGE.md`
