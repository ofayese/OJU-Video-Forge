# OJU Video Forge — Licensing Implementation Report (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This report summarizes the licensing implementation proposal for OJU Video Forge, including all draft documents, validation results, and outstanding decisions.

## 1. Executive Summary

OJU Video Forge proposes adopting an **open-core licensing architecture** with:

- **Community Edition**: Apache License 2.0 for core platform (proposed)
- **Commercial Edition**: Proprietary license for enterprise modules (proposed, not implemented)
- **Third-Party Components**: Original licenses preserved
- **AI Model Weights**: Independently licensed and tracked
- **Brand/Trademarks**: Reserved rights, separate policy

This proposal is **not yet approved** and does not create legal obligations.

## 2. Current License State

### 2.1 Repository Status (as of main @ 58b06fe)

| Aspect | Current State |
|--------|---------------|
| Root LICENSE file | **Absent** (no license file in repo) |
| NOTICE file | **Absent** |
| THIRD-PARTY-NOTICES | **Absent** |
| Package license metadata | `pyproject.toml`: `license = "Apache-2.0"` (declared but not effective) |
| Frontend package.json | `license: "Apache-2.0"` (declared but not effective) |
| GitHub license detection | **Inactive** (no LICENSE file) |
| Contributor agreements | **None** (implicit via PR) |
| Copyright headers | **Partial** (some files have headers) |

### 2.2 Existing Licensing Commitments

- **Dependabot PRs** assume Apache 2.0 (per `pyproject.toml`)
- **Security exceptions** (SECEX-*) are governance artifacts, not licenses
- **No external contributor CLAs** on file
- **No trademark registrations** filed (common law only)

## 3. Proposed Architecture

### 3.1 Open-Core Boundaries (Proposed)

```
Community Edition (Apache 2.0)          Commercial Edition (Proprietary)
├── app/                                 commercial/ (not implemented)
├── frontend/                            ├── enterprise_auth/ (not implemented)
├── desktop/                             ├── analytics/ (not implemented)
├── scripts/                             ├── compliance/ (not implemented)
├── compose*.yaml                        ├── support/ (not implemented)
├── alembic/                             └── marketplace/ (not implemented)
├── tests/
├── docs/development/
├── docs/architecture/
├── docs/operations/
├── docs/reviews/
├── .github/
├── pyproject.toml
├── requirements*.txt
└── frontend/package.json
```

### 3.2 License Compatibility Matrix (Proposed)

| Component | License | Compatible with Apache 2.0? | Action |
|-----------|---------|----------------------------|--------|
| Python deps (MIT, BSD, Apache) | Various | ✅ | Accept |
| Frontend deps (MIT, Apache) | Various | ✅ | Accept |
| Electron | MIT | ✅ | Accept |
| FFmpeg (built) | GPL-3.0 | ❌ (copyleft) | Isolate via subprocess; LEGAL_REVIEW_REQUIRED |
| x264 | GPL-2.0+ | ❌ (copyleft) | Isolate via subprocess; LEGAL_REVIEW_REQUIRED |
| espeak-ng | GPL-3.0+ | ❌ (copyleft) | Isolate via subprocess; LEGAL_REVIEW_REQUIRED |
| ComfyUI | GPL-3.0 | ❌ (copyleft) | Service isolation; LEGAL_REVIEW_REQUIRED |
| Ollama | MIT/Apache | ✅ | Accept |
| Kokoro | Apache-2.0 | ✅ | Bundle |
| spaCy models | MIT | ✅ | Bundle |
| Whisper (faster-whisper) | MIT | ✅ | Volume mount |
| Wan 2.2 | Unknown | ❓ | NOT APPROVED |

## 4. Draft Documents Created

All documents are in `docs/licensing-proposal/` and marked **DRAFT — NOT APPROVED — NOT EFFECTIVE**.

| Document | Purpose | Status |
|----------|---------|--------|
| `LICENSE-POLICY.draft.md` | Overall licensing architecture | Complete |
| `APACHE-2.0.draft.txt` | Unmodified Apache 2.0 text | Complete |
| `THIRD-PARTY-NOTICES.draft.md` | Dependency license inventory | Complete |
| `MODEL-LICENSES.draft.md` | AI model license registry | Complete |
| `TRADEMARKS.draft.md` | Brand/trademark policy | Complete |
| `CONTRIBUTING.draft.md` | Contribution guidelines + DCO | Complete |
| `COMMERCIAL-EULA.draft.md` | Commercial edition license template | Complete |
| `LICENSE-DECISION.draft.md` | Owner decision record | Complete |
| `LICENSE-SCOPE.draft.yaml` | Machine-readable file-scope manifest | Complete |
| `LICENSE-INVENTORY.csv` | Per-file license inventory | Complete |
| `RELEASE-COMPLIANCE-CHECKLIST.md` | Release-time validation steps | Complete |
| `LICENSING-IMPLEMENTATION-REPORT.md` | This report | Complete |

## 5. Validation Results

### 5.1 Static Analysis

- [x] `python -m ruff check app tests alembic scripts` — **PASS**
- [x] `python -m compileall -q app tests alembic scripts` — **PASS**
- [x] `python scripts/validate_repository.py` — **PASS**
- [x] `python scripts/validate_security_exceptions.py` — **PASS** (SECEX-2026-002 valid)
- [x] `python -m pytest tests/ -q` — **975 passed, 57 skipped**

### 5.2 License Tooling (Proposed)

The `scripts/validate_licenses.py` tool (to be implemented) will:
1. Scan all lockfiles for license metadata
2. Cross-reference with approved license list
3. Flag GPL/AGPL/unknown in community scope
4. Generate updated `THIRD-PARTY-NOTICES.md`
5. Fail CI on unapproved licenses

### 5.3 FFmpeg GPL Compliance

**Current State**: FFmpeg 7.1.5 built from source with `--enable-gpl --enable-version3 --enable-libx264`

**Compliance Strategy**:
- FFmpeg invoked via `subprocess.run()` — separate process boundary
- No dynamic linking between Python and FFmpeg
- Source code offer: Build script in Dockerfile, source at ffmpeg.org/releases
- Container metadata includes build provenance

**Risk Level**: **LEGAL_REVIEW_REQUIRED** — Subprocess isolation is a commonly cited GPL compliance pattern, but its sufficiency for this specific architecture (container distribution, static linking within FFmpeg binary, GPL-3.0 with x264) must be evaluated by legal counsel. The execution boundary is relevant evidence, not a complete legal determination.

### 5.4 ComfyUI GPL Compliance

**Current State**: ComfyUI runs as separate container service (`compose.gpu.yaml`) at pinned commit `0decb39ee5b5e17c200334589fc317dbbe98310e`

**Compliance Strategy**:
- Service boundary: separate container, internal network
- Communication: HTTP API only
- No code linking, no shared memory, no plugin architecture
- Model weights loaded by ComfyUI at runtime

**Risk Level**: **LEGAL_REVIEW_REQUIRED** — Service isolation is a commonly cited approach to avoid derivative work concerns, but whether this specific architecture (single product, integrated workflow, shared authentication) constitutes a derivative work or collective work under GPL must be evaluated by legal counsel.

**Open**: ComfyUI model checkpoint licenses (see MODEL-LICENSES.draft.md).

## 6. Ownership & Contributor Rights

### 6.1 Copyright Ownership (Proposed)

| Category | Owner |
|----------|-------|
| OVF-authored code | Individual contributors (joint copyright) |
| Brand assets | OJU Video Forge owner |
| Security exceptions | OJU Video Forge owner |
| Documentation | OJU Video Forge contributors |
| Test fixtures | OJU Video Forge contributors |

### 6.2 Contributor Grants (Proposed)

- **Inbound = Outbound**: PR submission = Apache 2.0 license grant
- **DCO Sign-off**: Required on all commits (`git commit -s`)
- **No separate CLA**: Following Apache project model
- **Employer rights**: Contributor certifies employer permission

### 6.3 Relicensing Constraints (Proposed)

- Existing Apache 2.0 contributions **cannot be revoked**
- Owner may **dual-license** community code commercially **only with additional agreements from all copyright holders**
- Commercial modules remain proprietary unless explicitly opened
- New contributions follow Apache 2.0 unless marked commercial-only

**Dual-licensing identical source code** (same code under both Apache 2.0 and proprietary terms) requires a separate contributor agreement granting sufficiently broad rights from every relevant copyright holder. This is not automatic and is not granted by the DCO or inbound=outbound alone.

## 7. Outstanding Decisions (Owner Required)

| # | Decision | Options | Recommendation | Status |
|---|----------|---------|----------------|--------|
| 1 | Approve open-core architecture | Approve / Revise / Reject | Approve | OWNER_APPROVAL_REQUIRED |
| 2 | Community Edition license | Apache 2.0 / MPL 2.0 / Other | Apache 2.0 | OWNER_APPROVAL_REQUIRED |
| 3 | Trademark registration | File / Maintain common law | File for "OJU Video Forge" | OWNER_APPROVAL_REQUIRED |
| 4 | Wan 2.2 model license | Approve / Replace / Remove | Remove until verified | OWNER_APPROVAL_REQUIRED |
| 5 | spacy-curated-transformers license | Verify upstream / Pin older | Verify upstream | LEGAL_REVIEW_REQUIRED |
| 6 | curated-transformers license | Verify upstream / Pin older | Verify upstream | LEGAL_REVIEW_REQUIRED |
| 7 | curated-tokenizers license | Verify upstream / Pin older | Verify upstream | LEGAL_REVIEW_REQUIRED |
| 8 | Commercial FFmpeg/x264 licenses | Evaluate / Budget | Evaluate for Commercial Edition | OWNER_APPROVAL_REQUIRED |
| 9 | Customer model license policy | Document / Enforce | Document in EULA | OWNER_APPROVAL_REQUIRED |
| 10 | LICENSE file activation | Create / Delay | Create upon approval | OWNER_APPROVAL_REQUIRED |
| 11 | GitHub license detection | Enable / Delay | Enable upon LICENSE creation | OWNER_APPROVAL_REQUIRED |
| 12 | FFmpeg GPL compliance | Legal review / Commercial license | Legal review | LEGAL_REVIEW_REQUIRED |
| 13 | ComfyUI GPL compliance | Legal review / Alternative | Legal review | LEGAL_REVIEW_REQUIRED |

## 8. Activation Sequence (Upon Approval)

1. **Owner approves** this proposal (all decision items resolved)
2. **Create operative files**:
   - `LICENSE` (Apache 2.0 text from `APACHE-2.0.draft.txt`)
   - `NOTICE` (generated from copyright holders)
   - `THIRD-PARTY-NOTICES.md` (from `THIRD-PARTY-NOTICES.draft.md`)
   - `MODEL-LICENSES.md` (from `MODEL-LICENSES.draft.md`)
   - Update `TRADEMARKS.md` (from `TRADEMARKS.draft.md`)
3. **Enable GitHub license detection** (auto-detects LICENSE)
4. **Update package metadata** (confirm `license: "Apache-2.0"`)
5. **Add copyright headers** to all source files (automated)
6. **Implement license validation CI** (`scripts/validate_licenses.py`)
7. **Publish first Apache 2.0 release** (run RELEASE-COMPLIANCE-CHECKLIST)
8. **Commercial Edition**: Separate repository, EULA, private distribution

## 9. Risk Register

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| GPL contamination via FFmpeg | Medium | High | Subprocess isolation; source offer; LEGAL_REVIEW_REQUIRED |
| GPL contamination via ComfyUI | Medium | High | Service isolation; API boundary; LEGAL_REVIEW_REQUIRED |
| Unknown model licenses | Medium | Medium | Audit each; NOT APPROVED until verified |
| Contributor copyright disputes | Low | High | DCO sign-off; clear CLA terms |
| Trademark infringement by forks | Medium | Medium | Clear fork policy; enforcement |
| Dual-licensing conflicts | Low | Medium | Clear ownership; contributor agreement |

## 10. Files Changed in This Proposal

### New Files (12)
```
docs/licensing-proposal/LICENSE-POLICY.draft.md
docs/licensing-proposal/APACHE-2.0.draft.txt
docs/licensing-proposal/THIRD-PARTY-NOTICES.draft.md
docs/licensing-proposal/MODEL-LICENSES.draft.md
docs/licensing-proposal/TRADEMARKS.draft.md
docs/licensing-proposal/CONTRIBUTING.draft.md
docs/licensing-proposal/COMMERCIAL-EULA.draft.md
docs/licensing-proposal/LICENSE-DECISION.draft.md
docs/licensing-proposal/LICENSE-SCOPE.draft.yaml
docs/licensing-proposal/LICENSE-INVENTORY.csv
docs/licensing-proposal/RELEASE-COMPLIANCE-CHECKLIST.md
docs/licensing-proposal/LICENSING-IMPLEMENTATION-REPORT.md
```

### Modified Files (0)
*No existing files modified — all proposals are additive drafts.*

### Existing Files Referenced
- `services/narration/Dockerfile` (promoted remediated version)
- `scripts/narration_*.sh` (new utility scripts)
- `compose.narration.yaml`, `compose.gpu.yaml` (service isolation)
- `requirements*.txt`, `frontend/package-lock.json` (dependency inventory)

## 11. Conclusion

This licensing implementation proposal provides a complete, reviewable open-core architecture for OJU Video Forge. All draft documents are prepared, validation passes, and outstanding decisions are clearly identified for owner action.

**No licenses are activated.** The owner retains full authority to approve, revise, or reject this proposal.

---
DRAFT — NOT APPROVED — NOT EFFECTIVE