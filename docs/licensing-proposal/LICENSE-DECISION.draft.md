# OJU Video Forge — License Decision Record (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This document records the owner's proposed licensing decisions for OJU Video Forge. It is the authoritative source for licensing governance proposals. **No decisions are effective until approved by the copyright owner.**

## 1. Decision Summary

| Decision | Status | Date | Owner |
|----------|--------|------|-------|
| Adopt open-core architecture | PROPOSED | — | — |
| Community Edition license: Apache 2.0 | PROPOSED | — | — |
| Commercial Edition: Proprietary | PROPOSED | — | — |
| Trademark reservation | PROPOSED | — | — |
| Model weights: Independent licensing | PROPOSED | — | — |
| FFmpeg GPL compliance strategy | LEGAL_REVIEW_REQUIRED | — | — |
| ComfyUI GPL compliance strategy | LEGAL_REVIEW_REQUIRED | — | — |

## 2. Component Classification Decisions

### 2.1 Community Edition (Apache 2.0 — Proposed)

| Path | Decision | Rationale |
|------|----------|-----------|
| `app/` | Community | Core platform logic |
| `frontend/` | Community | User interface |
| `desktop/` | Community | Electron shell |
| `scripts/` | Community | Operational tooling |
| `compose*.yaml` | Community | Deployment configs |
| `alembic/` | Community | Database migrations |
| `tests/` | Community | Test suite |
| `docs/development/` | Community | Developer docs |
| `docs/architecture/` | Community | Architecture docs |
| `docs/operations/` | Community | Operations docs |

### 2.2 Commercial Edition (Proprietary — Proposed, Not Implemented)

| Path | Decision | Rationale |
|------|----------|-----------|
| `commercial/` (new) | Commercial | Enterprise features (directory does not exist) |
| `brand/` | Proprietary | Trademarks reserved (directory does not exist in repo) |
| Installer EULA | Commercial | Commercial distribution |

### 2.3 Third-Party (Original Licenses Preserved)

| Component | License | Decision |
|-----------|---------|----------|
| Python dependencies | Various (MIT, BSD, Apache) | Preserve |
| Frontend dependencies | Various (MIT, Apache) | Preserve |
| Electron | MIT | Preserve |
| FFmpeg (built) | GPL-3.0 (with `--enable-gpl --enable-version3`) | Isolate via subprocess; LEGAL_REVIEW_REQUIRED |
| x264 | GPL-2.0+ | Isolate via subprocess; LEGAL_REVIEW_REQUIRED |
| espeak-ng | GPL-3.0+ | Isolate via subprocess; LEGAL_REVIEW_REQUIRED |
| ComfyUI | GPL-3.0-only | Service isolation; LEGAL_REVIEW_REQUIRED |
| Ollama models | Various | Independent |
| Docling OCR | Apache-2.0 | Preserve |

### 2.4 Model Weights (Independent Licensing)

| Model | License | Distribution |
|-------|---------|--------------|
| Kokoro-82M | Apache-2.0 | Bundled (build-time) |
| en_core_web_sm | MIT | Bundled (build-time) |
| faster-whisper-tiny | MIT | Volume-mounted |
| Wan 2.2 | Unknown | NOT APPROVED |
| Ollama models | Various | Runtime-pulled |
| ComfyUI checkpoints | Various | Runtime-loaded |

## 3. FFmpeg GPL Compliance Decision

**Decision**: PROPOSED — Build FFmpeg from source with `--enable-gpl --enable-version3`, invoke via subprocess, offer source code. **LEGAL_REVIEW_REQUIRED**.

**Rationale**:
- FFmpeg built with `--enable-gpl --enable-version3` → GPL-3.0 license
- x264 linked → GPL-2.0+ license (or commercial license required)
- Python application invokes FFmpeg via `subprocess.run()` — separate process
- No dynamic linking between Python and FFmpeg
- Container distribution requires source code offer per GPL-3.0 Section 6

**Implementation**:
1. Source code available at build-time URL (ffmpeg.org/releases)
2. Build script preserved in Dockerfile
3. Source offer notice in container metadata
4. Commercial edition: evaluate commercial FFmpeg/x264 licenses

**Risk Assessment**: **LEGAL_REVIEW_REQUIRED** — Subprocess isolation is a commonly cited GPL compliance pattern, but its sufficiency for this specific architecture (container distribution, static linking within FFmpeg binary) must be evaluated by legal counsel. The execution boundary is relevant evidence, not a complete legal determination.

## 4. ComfyUI GPL Decision

**Decision**: PROPOSED — Run ComfyUI as isolated container service; communicate via HTTP API only. **LEGAL_REVIEW_REQUIRED**.

**Rationale**:
- ComfyUI is GPL-3.0-only (as of upstream commit `0decb39ee5b5e17c200334589fc317dbbe98310e`)
- Service boundary (separate container, internal network)
- No code linking, no shared memory, no plugin architecture
- OVF sends generation requests via HTTP; ComfyUI returns results

**Risk Assessment**: **LEGAL_REVIEW_REQUIRED** — Service isolation is a commonly cited approach to avoid derivative work concerns, but whether this specific architecture (single product, integrated workflow, shared authentication) constitutes a derivative work or collective work under GPL must be evaluated by legal counsel. Model checkpoint licenses are a separate unresolved issue (see MODEL-LICENSES.draft.md).

**Unresolved**: ComfyUI model checkpoint licenses (see MODEL-LICENSES.draft.md).

## 5. Trademark Decision

**Decision**: PROPOSED — Reserve all trademarks; Apache 2.0 Section 6 applies.

**Implementation**:
- No trademark license granted
- Forks must rebrand
- Brand assets in `brand/` directory (not currently in repo)
- Desktop app branding replaced in community builds

## 6. Model Weight Distribution Decision

**Decision**: PROPOSED
- Bundled models (Kokoro, spaCy): Include license files in release
- Volume-mounted models (Whisper): Customer provides
- Runtime-pulled models (Ollama, ComfyUI): Customer responsibility

**Rationale**: Clear separation between OVF-distributed and customer-provided models.

## 7. Contributor Agreement Decision

**Decision**: PROPOSED — Inbound=outbound (Apache 2.0) with DCO sign-off.

**Rationale**: Standard Apache model; no separate CLA signing required. DCO 1.1 provides contribution-rights certification.

**Note**: Dual-licensing identical source code (same code under both Apache 2.0 and proprietary terms) would require a separate contributor agreement granting sufficiently broad rights from every relevant copyright holder. This is not automatic.

## 8. Dual-Licensing Decision

**Decision**: PROPOSED — Owner may dual-license Community Edition code commercially **only if** sufficient rights are obtained from all copyright holders (contributors). This requires a separate contributor agreement; DCO + inbound=outbound alone do not grant proprietary relicensing rights.

**Rationale**: Copyright holders (contributors) grant Apache 2.0 license; owner retains right to license same code under proprietary terms to commercial customers **only with additional agreements**.

## 9. Security Exception Independence

**Decision**: PROPOSED — SECEX-* security exceptions remain unaffected by licensing changes.

**Rationale**: Security governance is orthogonal to licensing. Exception records, signatures, and enforcement continue unchanged.

## 10. Production Deployment Authorization

**Decision**: PROPOSED — Licensing changes do not affect production deployment authorization.

**Rationale**: Production deployment requires explicit owner authorization per existing constraint `production_exposure_requires_explicit_authorization`.

## 11. Public Desktop Release Authorization

**Decision**: PROPOSED — Licensing changes do not affect public desktop release authorization.

**Rationale**: Public desktop release requires explicit owner approval per existing constraint `desktop_official_release_requires_owner_approval`.

## 12. Open Items Requiring Owner Decision

| Item | Options | Recommendation | Status |
|------|---------|----------------|--------|
| Wan 2.2 model license | Approve / Replace / Remove | Remove until license verified | OWNER_APPROVAL_REQUIRED |
| spacy-curated-transformers license | Verify upstream / Pin older | Verify upstream | LEGAL_REVIEW_REQUIRED |
| curated-transformers license | Verify upstream / Pin older | Verify upstream | LEGAL_REVIEW_REQUIRED |
| curated-tokenizers license | Verify upstream / Pin older | Verify upstream | LEGAL_REVIEW_REQUIRED |
| Commercial FFmpeg/x264 licenses | Evaluate / Budget | Evaluate for Commercial Edition | OWNER_APPROVAL_REQUIRED |
| Customer model license policy | Document / Enforce | Document in EULA | OWNER_APPROVAL_REQUIRED |
| Trademark registration | File / Maintain common law | File for "OJU Video Forge" | OWNER_APPROVAL_REQUIRED |
| FFmpeg GPL compliance | Legal review / Commercial license | Legal review | LEGAL_REVIEW_REQUIRED |
| ComfyUI GPL compliance | Legal review / Alternative | Legal review | LEGAL_REVIEW_REQUIRED |

## 13. Approval Record

| Role | Name | Signature | Date |
|------|------|-----------|------|
| Owner | — | — | — |
| Legal Counsel | — | — | — |

**This decision record is not effective until all approvals are recorded.**

---
DRAFT — NOT APPROVED — NOT EFFECTIVE