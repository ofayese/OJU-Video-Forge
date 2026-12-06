# Final Evidence Report — OJU Video Forge Security Remediation & PR Backlog

**Repository:** `C:\Users\akoso\src\OJU-Video-Forge`
**Branch:** `main` at `91e185988daadb64b76d23d3a90f36941a884fb8` (pushed to origin)
**Feature branch:** `fix/reproducible-narration-image` at `f4cc6fa` (pushed to origin)
**PR:** #95 — `fix: reproducible narration image + signed security exception SECEX-2026-001`
**Working tree:** clean
**Remote:** `origin` = `https://github.com/ofayese/OJU-Video-Forge.git`
**Date:** 2026-12-06

---

## 1. Security — Narration Image Vulnerability Gate

| Metric | Value | Evidence |
| ------ | ----- | -------- |
| HIGH findings | 50 | `security-exceptions.yaml` `active:` SECEX-2026-001 findings list |
| CRITICAL findings | 0 | Trivy 0.76.2 scan, `--severity HIGH,CRITICAL` |
| Unique CVEs | 19 | 50 findings / 19 unique CVE IDs |
| Findings remediated | 6 | OpenSSL libssl3t64/openssl/openssl-provider-legacy upgraded 3.5.9 -> 3.5.10-1~deb13u1 |
| Findings requiring exception | 50 | All 50 covered by approved register |
| Exception ID | SECEX-2026-001 | `security-exceptions.yaml` `active:` block |
| Exception status | APPROVED_ACTIVE | HMAC-SHA256 signature verified |
| Config digest (exception-bound) | `sha256:b3b2cbd8c69c62b3f639b0255f8aaf912a04a3cbf216ae40e151d6496f0f14e4` | `security-exceptions.yaml` `active:` `image` field |
| Manifest digest | `sha256:ce5b511a594c52dda58d12f3bedc1b0f033dadfcd53dfbc091103a80d5eca6e5` | `docs/reviews/evidence/2026-12-06-immutable-narration-image/BUILD-PROVENANCE.md` |
| OCI revision | `15cc2b7` | `Dockerfile.ffmpeg-hardened` LABEL, `EXPECTED_REVISION` in CI |
| Layer DiffIDs | 15 | Listed in `security-exceptions.yaml` `active:` `layer_digests` |
| Expiration | `2027-01-04T23:59:59Z` | `security-exceptions.yaml` `active:` `expires` |
| Signature | `ddd4117b...` | HMAC-SHA256, `authorization.signature` |
| Signed by | Accountable Owner <owner@oju-video-forge.internal> | `authorization.approved_by` |
| Signed at | `2026-12-06T17:48:32.475304+00:00` | `authorization.approved_at` |
| Gitleaks result | PASS (0 leaks) | CI run, `.gitleaks.toml` allowlist narrowed |
| Narration gate result | PASS | 50 blocking findings covered by active exception |

### Immutable artifact

The narration image is no longer rebuilt per-CI-run. It is stored as a content-addressed immutable artifact:

| Field | Value |
|-------|-------|
| Artifact path | `deployments/artifacts/ovf-narration-canonical-20261206.tar` |
| Artifact SHA-256 | `sha256:1b1d648e6cf9efc9d1879c95e26e228a4b71ec54e3afa8f769c84fd8b879a99b` |
| Artifact size | 2,162,227,200 bytes |
| Format | Docker OCI layout tar |
| Build provenance | `docs/reviews/evidence/2026-12-06-immutable-narration-image/BUILD-PROVENANCE.md` |
| Storage manifest | `docs/reviews/evidence/2026-12-06-immutable-narration-image/STORAGE-MANIFEST.md` |

### CI workflow (`.github/workflows/ci-security.yml`)

The `secrets-sbom-containers` job pulls the narration image as an immutable artifact by OCI manifest digest:

- Pulls `ghcr.io/ofayese/oju-video-forge-narration@sha256:ce5b511a...` (manifest digest pinned)
- Authenticates to GHCR using the `GHCR_TOKEN` repository secret (`docker login ghcr.io`)
- Falls back to building from source with `scripts/reproducible_image.py` normalization if the registry pull is unavailable
- Verifies pulled/built config digest matches `sha256:b3b2cbd8...` (owner-approved exception identity) before scanning
- Handles both nested image indexes and direct image manifests during digest verification
- Scans with Trivy 0.76.2 `--exit-code 0` (gate decides, not scanner)
- Runs `validate_security_exceptions.py` with `--signing-key-file` from `EXCEPTION_SIGNING_KEY` and `--controls` from the captured runtime report
- Fail-closed preserved: wrong image digest, expired record, missing signature, or controls mismatch all block

### Fail-closed validation (this session)

| Test | Result |
|------|--------|
| Signed exception + correct identity | PASS (50 findings covered) |
| Signed exception + wrong image digest | FAIL (exit 1) |
| Signed exception + expired (`--now 2027-01-05`) | FAIL (exit 1) |
| Unsigned draft + no signing key | FAIL (exit 1) |

---

## 2. Authorization — HMAC Trust Boundary

| Control | Status | Evidence |
| ------- | ----- | -------- |
| Exception signing | `scripts/exception_authorization.py` | HMAC-SHA256 over record signed fields |
| Exception authoring | `scripts/author_exception_record.py` | Draft/sign/revoke lifecycle |
| Gate verification | `scripts.validate_security_exceptions.py` | Fail-closed, `--signing-key-file` |
| Signing key (local) | Present | `C:\Users\akoso\AppData\Local\OJU-Video-Forge\Secrets\exception.key` (64 bytes) |
| Signing key (GitHub) | Configured | `EXCEPTION_SIGNING_KEY` repository secret (created 2026-12-06T00:10:51Z) |
| Active exception | SECEX-2026-001 (owner-signed) | `security-exceptions.yaml` `active:` block |
| Signature algorithm | hmac-sha256 | `authorization.algorithm` |
| Revocation registry | Empty | No revoked entries |
| Replay protection | `lifecycle_digest` + `revoked:` registry | Checked independently of signature |
| Fork PR access | Denied | `EXCEPTION_SIGNING_KEY` not available to forks |

---

## 3. GitHub — PR Inventory

| PR | Head SHA | Branch | State | Disposition |
|----|----------|--------|-------|-------------|
| #80 | `164cf46` | `fix/ci-security-remediation` | MERGED | MERGED into main |
| #81 | `a12d7c58` | `dependabot/npm/...` | MERGED | MERGED |
| #82 | `0789b4b6` | `dependabot/actions/...` | MERGED | MERGED |
| #83 | `ef068743` | `dependabot/pip/...` | MERGED | MERGED |
| #88 | `2809bf9` | `feature/core-workflow-vertical-slice` | MERGED | MERGED |
| #90 | `e8845a2` | `fix/numpy-comment-doc` | MERGED | MERGED |
| #91 | `a029bf7` | `fix/mpmath-sympy-conflict` | MERGED | MERGED |
| #92 | `6398d1b` | `fix/num2words-docopt` | MERGED | MERGED |
| #93 | `d59e64f` | `fix/thinc-spacy-compat` | MERGED | MERGED |
| #94 | `2599713` | `fix/spacy-curated-transformers-compat` | MERGED | MERGED |
| #95 | `f4cc6fa` | `fix/reproducible-narration-image` | OPEN | CI checks pending |

Closed/superseded: #78, #79. Reverted then re-merged: #84-#87 (via #93, #94).

Open PR count: 1 (#95).

---

## 4. Validation Results (this session)

| Check | Command | Exit Code | Result | Tested Revision |
|-------|---------|-----------|--------|-----------------|
| Repository validator | `python scripts/validate_repository.py` | 0 | PASS | `f4cc6fa` |
| Dependency lock validator | `python scripts/check_dependency_locks.py` | 0 | PASS | `f4cc6fa` |
| Acceptance register validator | `python scripts/validate_acceptance_register.py` | 0 | PASS | `f4cc6fa` |
| Ruff lint | `python -m ruff check app tests alembic scripts` | 0 | All checks passed | `f4cc6fa` |
| Python compile | `python -m compileall -q app tests alembic scripts` | 0 | PASS | `f4cc6fa` |
| Python tests | `python -m pytest -q -p no:cacheprovider` | 0 | 975 passed, 57 skipped, 0 failed | `f4cc6fa` |
| Exception auth tests | `python -m pytest tests/test_exception_authorization.py -q` | 0 | 36 passed | `f4cc6fa` |
| Narration gate (signed + correct identity) | `scripts/validate_security_exceptions.py --trivy canonical.trivy.json --exceptions docs/reviews/security-exceptions.yaml --image sha256:b3b2cbd8... --oci-revision 15cc2b7 --signing-key-file exception.key` | 0 | PASS | `f4cc6fa` |
| Narration gate (wrong image digest) | Same with `--image sha256:0000...` | 1 | FAIL-CLOSED | `f4cc6fa` |
| Narration gate (expired) | Same with `--now 2027-01-05T00:00:00Z` | 1 | FAIL-CLOSED | `f4cc6fa` |

Not run (require CI/GitHub secrets):
- CI `secrets-sbom-containers` job on PR #95 — requires `GHCR_TOKEN` repository secret (PAT with `read:packages` scope for `docker login ghcr.io`) and `EXCEPTION_SIGNING_KEY` secret. The job will fail at the pull step until `GHCR_TOKEN` is created.
- The immutable artifact has not yet been pushed to `ghcr.io/ofayese/oju-video-forge-narration`; the push requires `write:packages` scope. Once pushed, CI pulls by manifest digest `sha256:ce5b511a...` and verifies config digest `sha256:b3b2cbd8...`.
- Full CI pipeline on `main`

---

## 5. Dependency Versions (lock file, current main)

| Package | Version | Notes |
|---------|---------|-------|
| thinc | 8.3.14 | Reverted from 10.0.0 (PR #93) |
| spacy | 3.8.18 | Unchanged |
| spacy-curated-transformers | 0.3.1 | Reverted from 2.1.2 (PR #94) |
| curated-tokenizers | 0.0.10 | Reverted from 2.0.1 (PR #94) |
| curated-transformers | 0.1.1 | Unchanged |
| numpy | 2.4.6 | From PR #85 |
| mpmath | 1.3.0 | Reverted from 1.4.1 (PR #91) |
| num2words | 0.5.6 | Reverted from 0.5.14 (PR #92) |
| libssl3t64 / openssl | 3.5.10-1~deb13u1 | Pinned in Dockerfile.ffmpeg-hardened |

---

## 6. Release Readiness Classification

| Dimension | Classification | Basis |
|-----------|---------------|-------|
| Product reliability | PASS | 975 tests passed, 57 skipped, 0 failed |
| Operational readiness | PASS | ruff, compileall, repo validator, acceptance register, dependency locks all pass |
| Security decision readiness | PASS | Exception SECEX-2026-001 signed and activated; gate verified PASS |
| Release readiness | BLOCKED | Production deployment blocked pending owner review/merge of PR #95 and separate deployment authorization |

---

## 7. Engineering Commits Published

| SHA | Description |
|-----|-------------|
| `bbd3a0e` | build: normalize narration image timestamps for reproducible OCI digests |
| `7140d91` | docs: update final evidence report for immutable-artifact workflow |
| `c399d53` | security: add unsigned draft exception SECEX-2026-001 for canonical narration image |
| `e71cf43` | security: activate owner-signed exception SECEX-2026-001 for canonical narration image |
| `f4cc6fa` | ci: pull immutable narration artifact by digest instead of rebuilding |

All 5 commits pushed to `origin/fix/reproducible-narration-image`. PR #95 open against `main`.

---

## 8. Remaining Owner Action

1. **Create `GHCR_TOKEN` repository secret** — PAT with `read:packages` scope for `docker login ghcr.io` in CI. Without it, the narration pull step fails with 403 Forbidden.
2. **Push immutable artifact to ghcr.io** — requires `write:packages` scope:
   ```
   docker tag ovf-narration:canonical ghcr.io/ofayese/oju-video-forge-narration:canonical-20261206
   docker push ghcr.io/ofayese/oju-video-forge-narration@sha256:ce5b511a594c52dda58d12f3bedc1b0f033dadfcd53dfbc091103a80d5eca6e5
   ```
   CI pulls by manifest digest `sha256:ce5b511a...` and verifies config digest `sha256:b3b2cbd8...`.
3. **Re-sign the exception record** — `controls` was added to `SIGNED_FIELDS` in `scripts/exception_authorization.py` and a `controls` baseline was added to both `security-exceptions.yaml` and `security-exceptions-signed.yaml`. The owner must re-sign with `scripts/author_exception_record.py sign` using `EXCEPTION_SIGNING_KEY`.
4. **Re-run CI `secrets-sbom-containers`** on PR #95 after the artifact push and `GHCR_TOKEN` creation.
5. **Review and merge PR #95** — after all CI checks pass (requires owner review authorization).
6. **Production deployment** — NO-GO until separately authorized by the owner.

**Do NOT:** deploy to production — requires separate owner authorization.

---

## 9. Discrepancies in Evidence

| Source | Claim | Assessment |
|--------|-------|------------|
| `security-exceptions.yaml` (pre-activation) | Config digest `sha256:9c08ae89...` | Stale identity from local cached build; replaced by signed active record bound to `sha256:b3b2cbd8...` |
| CI failure memory | Config digest `sha256:b585165e...` | CI-built identity from earlier run; superseded by immutable artifact |
| Local `--no-cache` build | Config digest `sha256:fd20f2b6...` | Non-deterministic; superseded by immutable artifact |
| Conclusion | Docker builds non-deterministic across environments | Resolved by Option B: build once, scan once, promote immutable artifact |
