# OJU Video Forge — Owner Activation Decision Package

**Generated:** 2026-12-12
**Repository:** `C:\Users\akoso\src\OJU-Video-Forge`
**Base SHA:** `main @ 98d4d9b7349e44272e66081e0562bcbcadd26ba8`
**Technical changes branch:** `fix/licensing-readiness-reconciliation @ 820d605e8fe72f98ef0dddaf3aa0eb50ef934aab` (PR #111)
**Classification:** `LICENSING_TECHNICAL_CONTROLS_ACTIVE_LEGAL_APPROVAL_PENDING`
**Status:** DRAFT — NOT APPROVED — NOT EFFECTIVE

---

## A. Technical Readiness

### A.1 Final repository SHA

- `main @ 98d4d9b7349e44272e66081e0562bcbcadd26ba8` (all prior PRs #103-#110 merged)
- Technical changes on `fix/licensing-readiness-reconciliation @ 820d605e8fe72f98ef0dddaf3aa0eb50ef934aab` (PR #111, open, awaiting review)

### A.2 CI results (baseline, on main)

| Check | Result |
|-------|--------|
| `tests/test_validate_licenses.py` | 53 passed |
| Full `pytest` suite | 1028 passed, 57 skipped |
| `ruff check app tests alembic scripts` | All checks passed |
| `compileall -q app tests alembic scripts` | OK |
| `scripts/validate_repository.py` | PASS |
| `scripts/validate_acceptance_register.py` | PASS |
| `scripts/check_dependency_locks.py` | Pre-existing pip resolution failure (environmental, not caused by these changes) |
| ci-backend.yml YAML | Valid |

### A.3 Licensing validator status

- `scripts/validate_licenses.py`: implements `--advisory` (default, read-only, exits 0 on gaps) and `--release-gate` (fails closed, requires verified owner approval record)
- `scripts/license_authorization.py`: HMAC-SHA256 owner signing/verification; record binds to schema version, scope path + content digest, distribution target, repository revision, status/revocation (HMAC-signed), approved_at (timezone-aware, not future), expires (timezone-aware, not past)
- Verification key from protected env var sources (`LICENSE_APPROVAL_SIGNING_KEY` / `LICENSE_APPROVAL_SIGNING_KEY_FILE`); caller-supplied `--owner-signing-key-file` is local-dev fallback only
- No signing key configured in repository; no owner approval record created or signed

### A.4 Advisory CI integration status

- Added to `.github/workflows/ci-backend.yml` (PR #111): `scripts/validate_licenses.py --advisory --json`
- Read-only, no signing key, does not activate licensing, does not break CI on gaps, uploads machine-readable report as artifact
- PR #111 open, awaiting owner review/merge

### A.5 Release-gate authorization status

- Technically implemented and tested (53 license tests, including adversarial cases)
- NOT wired into CI/deployment/public release
- Cannot be activated by command-line switch alone; requires verified owner approval record
- Offline tests cover: missing approval record, forged flag, invalid/wrong/attacker-key HMAC, mismatched scope/target/revision, scope content modified, expired, revoked, non-APPROVED_ACTIVE status, unsupported schema, malformed YAML, statement mismatch, env-var key source, advisory non-blocking

### A.6 Dependency inventory reconciliation

See `docs/licensing-proposal/CURRENT-LICENSING-READINESS.md` (new, in PR #111). Key finding: 8 packages in lockfiles have newer versions than the license evidence on file was verified against (spacy-curated-transformers 2.1.2, curated-transformers 2.0.1, srsly 3.0.1, rfc3986 2.0.0, onnxruntime 1.32.0, tokenizers 0.23.3, pyyaml 6.0.4, @vitejs/plugin-react 6.3.1). All flagged VERIFICATION_REQUIRED.

### A.7 Test results

- Full suite: 1028 passed, 57 skipped (baseline on main)
- License tests: 53 passed
- Manual secret scan of tracked source: no secrets found

---

## B. Legal Readiness

### B.1 Community Edition ownership

- Proposed license: Apache License 2.0 (unmodified official text in `docs/licensing-proposal/APACHE-2.0.draft.txt`, SHA-256 `826631bed7f89b5ae502390589550f1a81dfbad1faf26f942cb0f63c67d2d866`)
- Scope: `app/`, `frontend/`, `desktop/`, `scripts/`, `compose*.yaml`, `alembic/`, `tests/`, `docs/**`, `.github/`, `pyproject.toml`, `requirements*.txt`, `frontend/package*.json`
- Copyright holder: "OJU Video Forge contributors" (per LICENSE-INVENTORY.csv)
- **No Contributor License Agreements on file**; DCO-only inbound=outbound proposed
- **Copyright ownership not documented** — joint ownership assumed but not verified

### B.2 Proposed Apache-2.0 scope

Boundaries defined in `docs/licensing-proposal/LICENSE-SCOPE.draft.yaml` and `LICENSE-INVENTORY.csv`. Third-party components (FFmpeg, x264, eSpeak NG, ComfyUI, Docling, Electron, etc.) retain original licenses and are NOT claimed as Apache-2.0. Model weights independently licensed and NOT covered by Apache-2.0.

**Gap:** `desktop/**` is marked community Apache-2.0, but brand assets in `desktop/electron/assets/branding/` are reserved trademark (per TRADEMARKS.draft.md). Scope should exclude brand assets or they must be replaced in community builds.

### B.3 GPL compliance dispositions

| Component | Version | License | Use | Distribution | Modified | Disposition |
|-----------|---------|---------|-----|--------------|----------|-------------|
| FFmpeg | 7.1.5 (from source) | GPL-3.0 (+x264 GPL-2.0+) | Invoked via subprocess | In narration Docker image | No (built unmodified) | **LEGAL_REVIEW_REQUIRED** |
| x264 | 2:0.164.3108+git31e19f9-2+b1 | GPL-2.0+ | Linked into FFmpeg | In narration Docker image | No | **LEGAL_REVIEW_REQUIRED** |
| eSpeak NG | 1.52.0+dfsg-5 | GPL-3.0+ | Invoked via subprocess | In narration Docker image | No | **LEGAL_REVIEW_REQUIRED** |
| ComfyUI | commit 0decb39e | GPL-3.0-only | Separate container, HTTP API | Separate container image | No | **LEGAL_REVIEW_REQUIRED** |

Subprocess isolation / service isolation documented as evidence but NOT a complete legal determination. Legal counsel opinion required before any distribution.

### B.4 Third-party redistribution obligations

- Source code offer required for GPL components in distributed Docker images
- NOTICE + THIRD-PARTY-NOTICES + MODEL-LICENSES must accompany releases
- Attribution required for MIT/BSD/Apache dependencies

### B.5 Model licensing status

| Model | License | Status | Disposition |
|-------|---------|--------|-------------|
| Kokoro-82M | Apache-2.0 | APPROVED | VERIFIED_FOR_PROPOSED_USE |
| en_core_web_sm | MIT | APPROVED | VERIFIED_FOR_PROPOSED_USE |
| faster-whisper-tiny | MIT | APPROVED | VERIFIED_FOR_PROPOSED_USE |
| faster-whisper-base/small | MIT (assumed) | PENDING_VERIFICATION | VERIFICATION_REQUIRED |
| Wan 2.2 (T2V-A14B/I2V-A14B/TI2V-5B/VAE/UMT5) | Apache-2.0 | APPROVED (verified) | VERIFIED_FOR_PROPOSED_USE (owner sign-off pending, decision matrix item 7) |
| Llama 3.2 / Mistral / codellama | Llama 3.2 Community / Mistral | PENDING_VERIFICATION | VERIFICATION_REQUIRED |
| SDXL base/refiner | Stability AI Community | PENDING_VERIFICATION | VERIFICATION_REQUIRED |

### B.6 Commercial EULA readiness

- `docs/licensing-proposal/COMMERCIAL-EULA.draft.md`: template, NOT implemented
- No commercial modules implemented (enterprise auth, RBAC, analytics, compliance, support, marketplace all "not implemented")
- Applies only to defined commercial components; preserves customer ownership of uploads/outputs
- Retain as approved-for-review template; do NOT activate

### B.7 Contributor rights

- DCO 1.1 sign-off proposed as sole contributor certification (inbound=outbound, Apache-2.0)
- No CLA; no copyright assignment
- Dual-licensing identical source (Apache + proprietary) would require separate contributor agreements — NOT granted by DCO
- No commercial relicensing rights established

### B.8 Trademark governance

- Marks: "OJU Video Forge", "OJU", "Forge Frame", OVF logo, desktop icon — all unregistered (common law)
- Brand assets reserved, NOT under Apache-2.0
- Contact method for trademark permission: NOT established (placeholder email removed)
- Forks must rebrand; no trademark license granted under Apache-2.0 Section 6

---

## C. Activation Decisions

| # | Decision | Supporting evidence | Files affected | Blocked? | Independently activatable? |
|---|----------|--------------------|----------------|----------|---------------------------|
| C1 | Activate Apache-2.0 as Community Edition license (create root LICENSE) | APACHE-2.0.draft.txt verified unmodified; scope defined in LICENSE-SCOPE.draft.yaml | LICENSE (new), NOTICE (new) | **YES** — owner approval + copyright ownership verification needed | No |
| C2 | Activate Commercial EULA template | COMMERCIAL-EULA.draft.md | COMMERCIAL-EULA.md | **YES** — no commercial modules implemented | No |
| C3 | Adopt DCO-only contribution policy | CONTRIBUTING.draft.md, LICENSE-POLICY.draft.md | CONTRIBUTING.md, LICENSE-POLICY.md | **YES** — owner approval needed | No |
| C4 | Dual-licensing contributor agreements | LICENSE-DECISION.draft.md §5, §8 | Contributor agreement template (new) | **YES** — needed before commercial relicensing | No |
| C5 | FFmpeg GPL legal review | LICENSE-DECISION.draft.md §3; THIRD-PARTY-NOTICES §5 | Narration Dockerfile, builds | **YES** — legal counsel opinion needed | No |
| C6 | ComfyUI GPL legal review | LICENSE-DECISION.draft.md §4; THIRD-PARTY-NOTICES §6 | compose.gpu.yaml, ComfyUI integration | **YES** — legal counsel opinion needed | No |
| C7 | Approve Wan 2.2 model for distribution | MODEL-LICENSES.draft.md §1.4 (Apache-2.0 verified) | MODEL-LICENSES.md | Owner sign-off pending | Yes (per model) |
| C8 | Approve curated packages (newer versions) | MODEL-LICENSES.draft.md §1.7 (VERIFICATION_REQUIRED) | requirements-narration-tts.lock.txt | **YES** — re-verify 2.1.2/2.0.1 | No |
| C9 | Approve third-party notices with pinned versions | THIRD-PARTY-NOTICES.draft.md | THIRD-PARTY-NOTICES.md | **YES** — update versions first | No |
| C10 | Adopt trademark & brand policy | TRADEMARKS.draft.md | TRADEMARKS.md | **YES** — contact email needed | No |
| C11 | Adopt release compliance checklist | RELEASE-COMPLIANCE-CHECKLIST.md | Release automation | **YES** | No |
| C12 | **Master: authorize license activation** | OWNER-DECISION-PACKAGE.md | All above | **YES** — requires C1-C11 | No |

**No activation is performed by this package.** All legally operative changes (root LICENSE, NOTICE, operative THIRD-PARTY-NOTICES.md, operative MODEL-LICENSES.md, COMMERCIAL-EULA.md, CONTRIBUTING.md, TRADEMARKS.md) remain prepared-but-pending.

---

## D. Release Readiness (reported separately, not collapsed)

| Release type | Status | Notes |
|--------------|--------|-------|
| Internal development use | READY | Advisory CI validates; no license activated |
| Community Edition licensing | BLOCKED | Owner approval on C1-C11 required |
| Commercial Edition licensing | BLOCKED | No commercial modules implemented; EULA is template only |
| Distribution of model weights | PARTIAL | Kokoro/en_core_web_sm/whisper-tiny verified; Wan 2.2 owner sign-off pending; others unverified |
| Distribution of third-party binaries/containers | BLOCKED | FFmpeg/x264/eSpeak NG/ComfyUI GPL legal review required |
| Public desktop release | BLOCKED | Requires separate owner approval (`desktop_official_release_requires_owner_approval`) |
| Production deployment | BLOCKED | Requires separate owner authorization (`production_exposure_requires_explicit_authorization`) |

---

## E. Final Classification

**`LICENSING_TECHNICAL_CONTROLS_ACTIVE_LEGAL_APPROVAL_PENDING`**

Rationale: Technical controls are implemented and validated (hardened release-gate authorization, advisory CI validation, dependency reconciliation, secret scan clean), but no legally operative license is active. All activation decisions (C1-C12) require explicit owner approval. Legal review is required for GPL components (C5, C6) before any distribution.

---

## F. Immediate Next Steps for Owner

1. **Review and merge PR #111** (`fix/licensing-readiness-reconciliation`) — technical only, no license activated
2. **Commission legal review** for FFmpeg/x264/eSpeak NG GPL compliance (C5) and ComfyUI GPL compliance (C6) before any distribution
3. **Re-verify licenses** for the 8 VERIFICATION_REQUIRED packages against newer lockfile versions (C8)
4. **Approve Wan 2.2 model** for distribution (C7) — technical verification complete
5. **Provide trademark contact email** (C10)
6. **Upon C1-C11 approval**, execute C12 to activate licenses (move draft docs to operative locations: LICENSE, NOTICE, THIRD-PARTY-NOTICES.md, MODEL-LICENSES.md, COMMERCIAL-EULA.md, CONTRIBUTING.md, TRADEMARKS.md)

**SECEX-2026-002 remains unchanged (expires 2027-01-04). No production deployment, no public desktop release, no signing key exposed, no owner signature fabricated.**
