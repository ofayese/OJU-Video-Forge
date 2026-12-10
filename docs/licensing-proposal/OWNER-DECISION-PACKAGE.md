# OJU Video Forge — Owner Decision Package for Licensing Proposal

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

**Commit**: `418f808df014e57a7494ee80d271025ee172b451` (main)
**Date**: 2026-12-10
**Prepared for**: Owner approval prior to any license activation

---

## Executive Summary

All 12 licensing proposal documents in `docs/licensing-proposal/` have been corrected, validated, and committed to main. The open-core strategy (Apache-2.0 Community Edition + Proprietary Commercial Edition) is documented with all known licensing inaccuracies resolved. **No license is activated** — all documents remain DRAFT pending explicit owner approval on each decision item below.

### Strategy Confirmed
- **Community Edition**: Apache-2.0 (code), third-party licenses retained, AI models independently licensed
- **Commercial Edition**: Proprietary EULA, commercial support, brand assets reserved
- **Third-party**: All dependency licenses preserved; no relicensing of upstream code
- **Models**: Each model carries its own license; unknown licenses = NOT APPROVED for distribution

---

## Decision Matrix — 12 Explicit Owner Decisions Required

| # | Decision Item | Document Reference | Category | Current Status | Required Owner Action |
|---|---------------|-------------------|----------|----------------|----------------------|
| 1 | **Activate Apache-2.0 as Community Edition license** | `APACHE-2.0.draft.txt` → `LICENSE` | Owner approval required | DRAFT — unmodified official text verified (SHA-256: `826631be...d2d866`); no root LICENSE; pyproject.toml/package.json declare no license | APPROVE / REJECT / MODIFY |
| 2 | **Activate Commercial EULA template** | `COMMERCIAL-EULA.draft.md` | Owner approval required | DRAFT — unimplemented modules removed, IP/feedback clauses fixed, exhibit numbering corrected | APPROVE / REJECT / MODIFY |
| 3 | **Adopt DCO-only contribution policy (no CLA)** | `CONTRIBUTING.draft.md`, `LICENSE-POLICY.draft.md` | Owner approval required | DRAFT — CLA mandate removed, DCO clarified | APPROVE / REJECT / MODIFY |
| 4 | **Accept dual-licensing requires separate contributor agreements** | `LICENSE-DECISION.draft.md`, `LICENSE-POLICY.draft.md` | Business decision required | DRAFT — qualified; current DCO insufficient for commercial relicensing | ACKNOWLEDGE / PROVIDE AGREEMENTS |
| 5 | **Accept FFmpeg GPL-3.0 / x264 GPL-2.0+ compliance requires legal review** | `LICENSE-DECISION.draft.md`, `THIRD-PARTY-NOTICES.draft.md` | Legal review required | **LEGAL_REVIEW_REQUIRED** — subprocess isolation evidence documented, legal sufficiency undetermined (evidence package: LICENSING-IMPLEMENTATION-REPORT.md §5.3.1-5.3.2) | COMMISSION LEGAL REVIEW / ACCEPT RISK / CHANGE BUILD |
| 6 | **Accept ComfyUI GPL-3.0-only compliance requires legal review** | `LICENSE-DECISION.draft.md`, `THIRD-PARTY-NOTICES.draft.md` | Legal review required | **LEGAL_REVIEW_REQUIRED** — service isolation (HTTP API) documented, derivative work analysis undetermined (evidence package: LICENSING-IMPLEMENTATION-REPORT.md §5.3.4) | COMMISSION LEGAL REVIEW / ACCEPT RISK / REMOVE INTEGRATION |
| 7 | **Approve Wan 2.2 model for commercial distribution** | `MODEL-LICENSES.draft.md` | Technical verification complete — owner approval required | **VERIFIED** — Apache-2.0 confirmed via github.com/Wan-Video/Wan2.2 LICENSE.txt + HF model cards (Wan-AI/Wan2.2-T2V-A14B, I2V-A14B, TI2V-5B); commercial ✅ redistribution ✅ | APPROVE / REPLACE / EXCLUDE |
| 8 | **Approve spacy-curated-transformers / curated-transformers / curated-tokenizers** | `MODEL-LICENSES.draft.md`, `THIRD-PARTY-NOTICES.draft.md` | Technical verification complete — owner approval required | **VERIFIED** — MIT confirmed via PyPI + GitHub (spacy-curated-transformers 0.3.1, curated-transformers 0.1.1, curated-tokenizers 0.0.10); software package licenses, not model-weight licenses | APPROVE / REPLACE / EXCLUDE |
| 9 | **Approve third-party notices with pinned versions** | `THIRD-PARTY-NOTICES.draft.md` | Owner approval required | DRAFT — versions from lockfiles, legal conclusions marked | APPROVE / UPDATE VERSIONS |
| 10 | **Adopt trademark & brand policy** | `TRADEMARKS.draft.md` | Owner approval required | DRAFT — placeholder email removed, brand/ dir noted missing, desktop paths corrected | APPROVE / PROVIDE CONTACT EMAIL |
| 11 | **Adopt release compliance checklist** | `RELEASE-COMPLIANCE-CHECKLIST.md` | Owner approval required | DRAFT — unsupported platforms removed, dynamic exception reference | APPROVE / ADD PLATFORMS |
| 12 | **Authorize license activation (move from DRAFT to EFFECTIVE)** | All documents | Owner approval required (master blocker) | **BLOCKED** — requires explicit owner approval on items 1-11 | SIGN-OFF ON ALL ABOVE |

**Category legend**:
- **Technical verification complete**: Facts verified against upstream/official sources; owner approval still required to act.
- **Legal review required**: Legal counsel opinion needed; no clearance claimed.
- **Business decision required**: Owner business judgment needed (no legal blocker identified).
- **Copyright ownership unresolved**: No CLA/contributor agreement registry; joint ownership assumed but not documented.
- **Owner approval required**: Explicit owner sign-off needed before any change takes effect.

---

## Evidence Summary

### Security Posture (Current)
- **SECEX-2026-002**: APPROVED_ACTIVE — expires 2027-01-04
- Narration worker image: `ghcr.io/ofayese/oju-video-forge-narration@sha256:6209dec1ed6dfd7d31152178911ee75a6a3037a626c286f85d41aecb98a76ab3`
- Trivy scan: 50 HIGH / 0 CRITICAL (all covered by active exception)
- All post-merge CI workflows: SUCCESS

### Test Results (Current)
- Python tests: 975 passed, 57 skipped
- Ruff: clean
- Compile check: passes
- Repository validation: passes
- Frontend: typecheck + tests + build pass

### Technical Evidence
| Component | Evidence |
|-----------|----------|
| FFmpeg build | `services/narration/Dockerfile` — `--enable-gpl --enable-version3 --enable-libx264`, source SHA-256: `de668509caf9e35e3cd162473441fdb29538c6d96ed080292b3cf9e6fc5d558f` |
| ComfyUI commit | `0decb39ee5b5e17c200334589fc317dbbe98310e` (GPL-3.0-only) |
| Dependency lockfiles | `requirements.lock.txt`, `requirements-narration.lock.txt`, `requirements-narration-tts.lock.txt`, `frontend/package-lock.json` |
| Model revisions | Documented in `MODEL-LICENSES.draft.md` with SHA-256s where available |
| Wan 2.2 license | Apache-2.0 verified via github.com/Wan-Video/Wan2.2 LICENSE.txt + HF model cards (Wan-AI/Wan2.2-T2V-A14B, I2V-A14B, TI2V-5B) |
| spaCy curated licenses | MIT verified via PyPI + GitHub (spacy-curated-transformers 0.3.1, curated-transformers 0.1.1, curated-tokenizers 0.0.10) |

---

## Unresolved Risks Requiring Owner Attention

### 1. FFmpeg / x264 GPL Compliance (HIGH RISK)
- **Issue**: Narration worker builds FFmpeg with `--enable-gpl --enable-version3 --enable-libx264` → GPL-3.0 binary with x264 (GPL-2.0+)
- **Current mitigation**: Subprocess isolation (FFmpeg invoked via `subprocess.run()`), no dynamic linking into Python
- **Gap**: Subprocess isolation is a commonly cited pattern but not a complete legal determination for container distribution
- **Required**: Legal counsel opinion on whether this satisfies GPL-3.0 source offer requirements for Docker image distribution

### 2. ComfyUI GPL Compliance (HIGH RISK)
- **Issue**: ComfyUI at pinned commit is GPL-3.0-only; runs as separate container via HTTP API
- **Current mitigation**: Service boundary, no code linking, model weights loaded at runtime
- **Gap**: "Single product with integrated workflow" may trigger derivative work analysis; collective work doctrine unclear
- **Required**: Legal counsel opinion on whether service isolation suffices for GPL-3.0-only compliance

### 3. Unknown Model Licenses (PARTIALLY RESOLVED)
- **Wan 2.2 (T2V-A14B / I2V-A14B / TI2V-5B / VAE / UMT5 XXL)**: License verified as Apache-2.0 via github.com/Wan-Video/Wan2.2 LICENSE.txt + HF model cards. Technical verification complete; owner approval still required via decision matrix item 7.
- **spacy-curated-transformers 0.3.1 / curated-transformers 0.1.1 / curated-tokenizers 0.0.10**: License verified as MIT via PyPI + GitHub. Software package licenses (not model-weight licenses). Technical verification complete; owner approval still required via decision matrix item 8.
- **kokoro voice packs**: Individual pack licenses unverified.
- **faster-whisper-base/small**: License assumed MIT; verify upstream.
- **Required**: Owner sign-off on verified licenses before commercial edition ships.

### 4. Dual-Licensing Contributor Agreements (GOVERNANCE)
- **Issue**: DCO (Developer Certificate of Origin) only covers Apache-2.0 inbound; does not grant rights for proprietary commercial relicensing
- **Required**: Separate contributor license agreements for any contributor whose code may be in commercial edition

---

## Validation Performed

| Check | Result |
|-------|--------|
| `LICENSE-SCOPE.draft.yaml` YAML syntax | ✅ Valid |
| `LICENSE-INVENTORY.csv` CSV structure | ✅ Valid (43 rows) |
| `APACHE-2.0.draft.txt` integrity | ✅ Unmodified official text (SHA-256: `826631bed7f89b5ae502390589550f1a81dfbad1faf26f942cb0f63c67d2d866`) |
| Cross-document path consistency | ✅ Scope uses glob patterns; inventory is granular — expected |
| Secret scan (API keys, tokens, passwords) | ✅ Clean (only public commit SHAs found) |
| Markdown structure | ✅ All 10 .md files parse correctly |
| DRAFT headers present | ✅ All 12 documents marked **DRAFT — NOT APPROVED — NOT EFFECTIVE** |

---

## Next Steps Upon Owner Approval

1. **Legal review commissioned** for Items 5 & 6 (FFmpeg, ComfyUI GPL compliance)
2. **Model license verification complete** for Items 7 & 8 (Wan 2.2 Apache-2.0 verified; spaCy curated MIT verified) — owner sign-off pending
3. **Contributor agreement template** drafted for Item 4
4. **Trademark contact email** provided for Item 10
5. **All DRAFT headers removed** and documents moved to operative locations:
   - `APACHE-2.0.draft.txt` → `LICENSE` (repo root)
   - `THIRD-PARTY-NOTICES.draft.md` → `THIRD-PARTY-NOTICES.md`
   - `MODEL-LICENSES.draft.md` → `MODEL-LICENSES.md`
   - `TRADEMARKS.draft.md` → `TRADEMARKS.md` (or `docs/brand/TRADEMARKS.md`)
   - `COMMERCIAL-EULA.draft.md` → `COMMERCIAL-EULA.md` (commercial repo)
   - Others → `docs/licensing/` as reference
6. **Release checklist** integrated into release automation
7. **CI gate** added: `scripts/validate_licenses.py` fails on unapproved licenses

---

## Sign-Off

| Decision Item | Owner Decision | Date | Notes |
|---------------|----------------|------|-------|
| 1. Activate Apache-2.0 | | | |
| 2. Activate Commercial EULA | | | |
| 3. DCO-only policy | | | |
| 4. Dual-licensing agreements | | | |
| 5. FFmpeg GPL legal review | | | |
| 6. ComfyUI GPL legal review | | | |
| 7. Wan 2.2 model approval | | | |
| 8. spaCy curated packages | | | |
| 9. Third-party notices | | | |
| 10. Trademark policy | | | |
| 11. Release checklist | | | |
| 12. **License activation authorized** | | | **ALL ABOVE MUST BE APPROVED** |

---

**This package documents the current state. No license is active. No distribution rights granted. Owner must explicitly approve each item above before any license becomes effective.**

---
DRAFT — NOT APPROVED — NOT EFFECTIVE