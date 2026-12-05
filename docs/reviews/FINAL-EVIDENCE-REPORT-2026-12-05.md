# Final Evidence Report — OJU Video Forge Security Remediation & PR Backlog

**Repository:** `C:\Users\akoso\src\OJU-Video-Forge`
**Branch:** `main` at `9c931c4` (includes MD060 fix commit `7536d34`)
**Working tree:** clean (two doc files committed: `PER-FINDING-DECISION-MATRIX-NARRATION-HIGH.md` at `7536d34`, `FINAL-EVIDENCE-REPORT-2026-12-05.md` at `9c931c4`)
**Remote:** `origin` = `https://github.com/ofayese/OJU-Video-Forge.git`
**Date:** 2026-12-05

---

## 1. Security

| Metric | Value | Evidence |
| ------ | ----- | -------- |
| HIGH findings | 56 | `remed.trivy.json`, validated by gate |
| CRITICAL findings | 0 | `remed.trivy.json`, `baseline-meta.json` |
| Unique CVEs | 19 | 56 findings / 19 unique CVE IDs |
| Findings remediated | 0 | `fixed_versions_present: 0` in scan metadata |
| Findings requiring exception | 56 | All 56; no trixie-security fix available today |
| Image digest | `sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48` | `remed.trivy.json` Metadata.ImageID |
| OCI revision | `15cc2b7` | `remed.trivy.json` ImageConfig Labels |
| Layer DiffIDs | 0 in scan; supplied via `--layers` | Gate requires `--layers` when scan lacks RootFS |
| Gitleaks result | PASS (0 leaks) | CI run 47454270418; `.gitleaks.toml` allowlist narrowed |
| Narration gate result | FAIL-CLOSED (exit 1) | `validate_security_exceptions.py`, no `active:` block |

**Discrepancies in pre-existing evidence:**

| File | Image | Revision | Findings | Status |
| ---- | ----- | -------- | -------- | ------ |
| `remed.trivy.json` (actual scan) | `sha256:9a5e2c61...48` | `15cc2b7` | 56 | **Authoritative** |
| `security-exceptions.yaml` (`proposed:`) | `sha256:9a5e2c61...48` | `15cc2b7` | 56 | Matches actual scan |
| `security-exception-inventory-verified.json` | `sha256:8e082263...9a` | `584672ba...d68` | 61 | **Stale — different image** |
| `ci_equivalent_exception_demo.py` | `sha256:8e082263...9a` | `584672ba...d68` | 61 | **Stale — references non-existent `validate_v3.py`** |

The 61-finding baseline includes 5 `login` package findings + `ncurses-bin` CVE-2025-69720 absent from the actual scan. Per-finding decision matrix published at `docs/reviews/PER-FINDING-DECISION-MATRIX-NARRATION-HIGH.md`.

**Remediation investigation:**

- 0 findings resolvable by supported trixie updates today; 0 by backports
- Safe package removal (O6): would remove up to 11 of 56 findings but not eliminate the need for exceptions
- `libsndfile1` CVE-2026-37555: genuinely unfixed upstream
- Conclusion: no supported remediation reduces the exception requirement below 56 findings today

---

## 2. Authorization

### Synthetic exception test results (10/10 PASS)

| # | Scenario | Exit Code | Result |
| - | -------- | --------- | ------ |
| 1 | Zero active exceptions | 1 | 56 UNAPPROVED findings, "no active exception block present" |
| 2 | Three signed exceptions | 1 | 53 UNCOVERED findings |
| 3 | Full coverage (signed) | 0 | PASS |
| 3b | Full coverage (unsigned) | 1 | "no owner authorization block" |
| 4 | Expired approval | 1 | Expired check fails |
| 5 | Tampered approval | 1 | Signature mismatch / VERSION-CHANGED |
| 6 | Wrong image identity | 1 | "not the scanned image" |
| 6b | Wrong OCI revision | 1 | OCI revision mismatch |
| 7 | Revoked approval | 1 | Revoked check fails |
| 8 | No signing key (untrusted PR) | 1 | "no verification key provided" |

### Signing readiness

- Draft exception record: `C:\Users\akoso\AppData\Local\Temp\kilo\sec-test\draft-exception.yaml`
- Covers all 56 findings, DRAFT status, unsigned, expires 2027-01-04 (30 days)
- Image: `sha256:9a5e2c61...48`, revision `15cc2b7`
- **NOT signed, NOT activated, NOT placed in real `security-exceptions.yaml`**

### Revocation and replay protection

- `revoked:` registry checked independently of signature
- Revoked exception IDs can never be authorized, even with valid signature
- `lifecycle_digest` prevents status/revocation changes without re-signing
- Expired records fail closed

### Owner decisions still needed

1. **Vulnerability risk acceptance** — accept residual risk for all 56 HIGH findings
2. **Exception signing** — sign draft record via `scripts/author_exception_record.py sign` with `EXCEPTION_SIGNING_KEY`
3. **Exception activation** — place signed `active:` record in `docs/reviews/security-exceptions.yaml`
4. **PR #80 merge** — merge `fix/ci-security-remediation` (`e59a04f`) into `main` (blocked by narration gate)
5. **Production deployment** — NO-GO until all above complete

---

## 3. GitHub — PR Inventory

| PR | Head SHA | Branch | State | Mergeable | Changes included in main? | Disposition |
|----|----------|--------|-------|-----------|---------------------------|-------------|
| #78 | `07861ae0` | `fix/narration-trivy-evidence-ci` | CLOSED | — | Yes (superseded by #80) | CLOSED_SUPERSEDED |
| #79 | `7546344c` | same as #80 | CLOSED | — | Yes (duplicate of #80) | CLOSED_SUPERSEDED |
| #80 | `2c0f2a7` | `fix/ci-security-remediation` | OPEN | MERGEABLE | No | OPEN_BLOCKED (narration security gate) |
| #81 | `a12d7c58` | `dependabot/npm/...` | MERGED | — | Yes | MERGED |
| #82 | `0789b4b6` | `dependabot/actions/...` | MERGED | — | Yes | MERGED |
| #83 | `ef068743` | `dependabot/pip/...` | MERGED | — | Yes | MERGED |
| #84 | `6ca5ccea` | `dependabot/pip/thinc-10.0.0` | MERGED | — | No (reverted by #93) | MERGED then REVERTED |
| #85 | `bf99ca2e` | `dependabot/pip/numpy-2.4.6` | MERGED | — | Yes | MERGED |
| #86 | `bee69530` | `dependabot/pip/curated-tokenizers-2.0.1` | MERGED | — | No (reverted by #94) | MERGED then REVERTED |
| #87 | `fc6261d2` | `dependabot/pip/spacy-curated-transformers-2.1.2` | MERGED | — | No (reverted by #94) | MERGED then REVERTED |
| #88 | `2809bf9` | `feature/core-workflow-vertical-slice` | MERGED | — | Yes | MERGED |
| #90 | `e8845a2` | `fix/numpy-comment-doc` | MERGED | — | Yes | MERGED |
| #91 | `a029bf7` | `fix/mpmath-sympy-conflict` | MERGED | — | Yes | MERGED |
| #92 | `6398d1b` | `fix/num2words-docopt` | MERGED | — | Yes | MERGED |
| #93 | `d59e64f` | `fix/thinc-spacy-compat` | MERGED | — | Yes | MERGED |
| #94 | `2599713` | `fix/spacy-curated-transformers-compat` | MERGED | — | Yes | MERGED |

**Open PR count: 1 (PR #80, blocked)**

**Dependency PRs #84–#87:** All merged by Dependabot, then their incompatible changes (thinc 10.0.0, curated-tokenizers 2.0.1, spacy-curated-transformers 2.1.2) were reverted by PRs #93 and #94. `scripts/check_dependency_locks.py` now PASSES (exit 0) with thinc 8.3.14, curated-tokenizers 0.0.10, spacy-curated-transformers 0.3.1, and one stale hash removed.

---

## 4. Validation Results (this session)

| Check | Command | Exit Code | Result | Tested Revision |
|-------|---------|-----------|--------|-----------------|
| Repository validator | `python scripts/validate_repository.py` | 0 | PASS | `9c931c4` |
| Dependency lock validator | `python scripts/check_dependency_locks.py` | 0 | PASS | `9c931c4` |
| Acceptance register validator | `python scripts/validate_acceptance_register.py` | 0 | PASS | `9c931c4` |
| Ruff lint | `python -m ruff check app tests alembic scripts` | 0 | All checks passed | `9c931c4` |
| Python tests | `python -m pytest -q -p no:cacheprovider` | 0 | 975 passed, 57 skipped, 0 failed | `9c931c4` |
| Frontend typecheck | `cd frontend && npm run typecheck` | 0 | Pass | `9c931c4` |
| Frontend tests | `cd frontend && npm test` | 0 | 104 passed, 104 total | `9c931c4` |
| Markdownlint (MD060) | `markdownlint docs/reviews/PER-FINDING-DECISION-MATRIX-NARRATION-HIGH.md` | 0 MD060 errors | MD060 fixed; MD013 pre-existing | `9c931c4` |

---

## 5. Dependency Versions (lock file, current main)

| Package | Version | Notes |
|---------|---------|-------|
| thinc | 8.3.14 | Reverted from 10.0.0 (PR #93); spaCy 3.8.18 requires thinc<8.4.0 |
| spacy | 3.8.18 | Unchanged |
| spacy-curated-transformers | 0.3.1 | Reverted from 2.1.2 (PR #94); incompatible with curated-transformers 0.1.1 |
| curated-tokenizers | 0.0.10 | Reverted from 2.0.1 (PR #94) |
| curated-transformers | 0.1.1 | Unchanged |
| numpy | 2.4.6 | From PR #85; compatible |
| mpmath | 1.3.0 | Reverted from 1.4.1 (PR #91); sympy 1.14.0 requires mpmath<1.4 |
| num2words | 0.5.6 | Reverted from 0.5.14 (PR #92); docopt>=0.6.2 unavailable |

---

## 6. Release Readiness Classification

| Dimension | Classification | Basis |
|-----------|---------------|-------|
| Product reliability | PASS | 975 tests passed, 57 skipped, 0 failed |
| Operational readiness | PASS | ruff, compileall, repo validator, acceptance register, dependency locks all pass |
| Security decision readiness | BLOCKED (owner action required) | 56 unapproved HIGH findings; no active exception; gate fail-closed |
| Release readiness | BLOCKED | Production deployment blocked by security gate |

---

## 7. Working Tree State

| File | Status |
|------|--------|
| `docs/reviews/PER-FINDING-DECISION-MATRIX-NARRATION-HIGH.md` | Committed (7536d34) — MD060 table alignment fixed |
| `docs/reviews/FINAL-EVIDENCE-REPORT-2026-12-05.md` | Committed (9c931c4) — this report |
| `docs/reviews/security-exceptions.yaml` | Unchanged — `proposed:` block only, no `active:` |
| `requirements-narration-tts.lock.txt` | Committed (9c931c4) — thinc 8.3.14, curated packages reverted, stale hash removed |

---

## 8. Remaining Owner Approvals

1. **Vulnerability exception signing** — owner must sign draft record via `scripts/author_exception_record.py`
2. **Vulnerability exception activation** — owner must place signed `active:` block in `security-exceptions.yaml`
3. **PR #80 merge** — blocked until #1 and #2 complete; narration gate FAIL-CLOSED
4. **Production deployment** — NO-GO until all above complete

**Do NOT:** sign exceptions, activate exceptions, merge PRs, or deploy — all require owner authorization.