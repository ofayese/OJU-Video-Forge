# Final Evidence Report — OJU Video Forge Security Remediation & PR Backlog

**Repository:** `C:\Users\akoso\src\OJU-Video-Forge`
**Branch:** `main` at `91e185988daadb64b76d23d3a90f36941a884fb8` (pushed to origin)
**Working tree:** modified — `docs/reviews/FINAL-EVIDENCE-REPORT-2026-12-05.md`, `scripts/reproducible_image.py`; untracked `docs/reviews/security-exceptions-pending.yaml`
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
| Image digest (exception-bound) | `sha256:9c08ae89979e6f040437102c91e9570275a4acd593c63429aae59a503412f108` | `security-exceptions.yaml` `active:` SECEX-2026-001 (stale identity — see mismatch below) |
| Config digest (exception-bound) | `sha256:9c08ae89979e6f040437102c91e9570275a4acd593c63429aae59a503412f108` | `security-exceptions.yaml` `active:` `image` field |
| Config digest (canonical normalized) | `sha256:b3b2cbd8c69c62b3f639b0255f8aaf912a04a3cbf216ae40e151d6496f0f14e4` | `docs/reviews/security-exceptions-pending.yaml` DRAFT (unsigned) |
| Manifest digest (canonical normalized) | `sha256:ce5b511a...eca6e5` | `scripts/extract_identity.py` output |
| Top-level digest (local cached build) | `sha256:1ab9a0ddd30345ab4ffc16ef4c100820f72e65f4039f9248df9032fb9df50587` | Local build evidence |
| OCI revision | `15cc2b7` | `Dockerfile.ffmpeg-hardened` LABEL, `EXPECTED_REVISION` in CI |
| Layer DiffIDs | 16 | Listed in `security-exceptions.yaml` `active:` `layer_digests` |
| Gitleaks result | PASS (0 leaks) | CI run, `.gitleaks.toml` allowlist narrowed |
| Narration gate result | FAIL-CLOSED | Image identity mismatch: exception-bound `9c08ae89...` != CI-built `b585165e...` / local `--no-cache` `fd20f2b6...` |

### Image identity mismatch (open blocker)

The owner-signed `active:` exception SECEX-2026-001 binds to config digest
`sha256:9c08ae89...` (from a local cached build). CI on `91e1859` produced config
digest `sha256:b585165e...`. A local `--no-cache` rebuild in this session produced
config digest `sha256:fd20f2b6...` after `reproducible_image.py` post-processing
(`created` reset to `1970-01-01T00:00:00Z`, OCI revision `15cc2b7` verified).
A canonical normalized build produced config digest `sha256:b3b2cbd8...`.

Docker image builds are **not deterministic across environments**. The
`reproducible_image.py` step fixes the `created` timestamp within a CI run, but
cannot guarantee identical layer content across different Docker daemons, base
image pulls, or apt snapshot mirrors. Layers 6, 11, and 13 embed package-manager
timestamps in file contents — byte-for-byte cross-build reproducibility is
impractical. The gate therefore fails closed because the declared image identity
does not match the scanned image.

**Selected lifecycle:** Option B — build once, scan once, promote immutable artifact. The
canonical artifact (`canonical.tar`, `canonical.norm.tar`) is pinned at config digest
`sha256:b3b2cbd8...` with OCI revision `15cc2b7`, 50 HIGH findings, 0 CRITICAL. A
draft exception bound to this identity exists at
`docs/reviews/security-exceptions-pending.yaml` (50 findings, status `DRAFT`,
unsigned, expires `2027-01-04T23:59:59Z`).

**Required owner action:** The owner must run CI once, capture the actual config
digest produced by CI, and sign a new `active:` exception for that identity using
`scripts/author_exception_record.py sign` with `EXCEPTION_SIGNING_KEY`.

### Fail-closed validation (this session)

`validate_security_exceptions.py` run against `canonical.trivy.json` with the
DRAFT exception (`docs/reviews/security-exceptions-pending.yaml`) and no
signing key correctly reported:
- `no 'active' exception block present (gate blocking)` — the YAML has `draft:`,
  not `active:`; only `active:` can authorize
- All 50 findings listed as UNAPPROVED

This confirms the gate fails closed when no valid owner-signed active exception
exists.

### CI workflow verification

`.github/workflows/ci-security.yml` `secrets-sbom-containers` job:
- Builds narration image with `--pull --build-arg OCI_REVISION=15cc2b7` (line 236-239) ✓
- Saves image tar with `docker save` (line 248) ✓
- Reprocesses with `scripts/reproducible_image.py` to pin `created` to epoch and normalize layer file mtimes (lines 255-259) ✓
  - Verified locally: Docker 29.10.1 `docker save` produces hybrid format
    (`index.json` + `blobs/sha256/`) compatible with `reproducible_image.py`
- Scans extracted OCI layout with Trivy 0.76.2 `--exit-code 0` (lines 288-297) ✓
- Verifies OCI revision matches `EXPECTED_REVISION=15cc2b7` (lines 298-341) ✓
- Runs `validate_security_exceptions.py` with `--signing-key-file` from
  `EXCEPTION_SIGNING_KEY` secret (lines 400-406) ✓
- `--exit-code 0` on narration scan so the gate (not the scanner) decides ✓

No CI workflow bug found. The format compatibility concern (`docker save` legacy
vs OCI layout) does not apply to Docker 29.10.1; the hybrid output works with
`reproducible_image.py`. On GitHub Actions runners, if `docker save` produces
pure legacy format, change line 248 to `docker image save --format oci`.

---

## 2. Authorization — HMAC Trust Boundary

| Control | Status | Evidence |
| ------- | ----- | -------- |
| Exception signing | `scripts/exception_authorization.py` | HMAC-SHA256 over record signed fields |
| Exception authoring | `scripts/author_exception_record.py` | Draft/sign/revoke lifecycle |
| Gate verification | `scripts/validate_security_exceptions.py` | Fail-closed, `--signing-key-file` |
| Signing key | NOT configured | `EXCEPTION_SIGNING_KEY` GitHub secret absent |
| Active exception | SECEX-2026-001 (owner-signed, stale identity) | `security-exceptions.yaml` `active:` block |
| Pending draft | SECEX-2026-001 (DRAFT, unsigned) | `security-exceptions-pending.yaml`, 50 findings, bound to `b3b2cbd8...` |
| Signature algorithm | hmac-sha256 | `authorization.algorithm` |
| Signature | `ba81e3b4...` | Bound to image `9c08ae89...` (stale identity — new signature required for `b3b2cbd8...`) |
| Revocation registry | Empty | No revoked entries |
| Replay protection | `lifecycle_digest` + `revoked:` registry | Checked independently of signature |
| Fork PR access | Denied | `EXCEPTION_SIGNING_KEY` not available to forks |

### Owner authorization cannot be forged

- `verify_owner_authorization` requires a valid HMAC-SHA256 signature over the
  record's signed fields, produced with `EXCEPTION_SIGNING_KEY` held outside
  the repository.
- Without the signing key, `verify_owner_authorization` returns
  `"no verification key provided"` and the gate fails closed.
- A free-text `owner_approval_ref` is NOT sufficient; an `authorization:` block
  with a verifiable signature is required.
- The `revoked:` registry prevents replay of pre-revocation signed copies.
- Expired records fail closed (`expires <= now`).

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

Closed/superseded: #78, #79. Reverted then re-merged: #84-#87 (via #93, #94).

Open PR count: 0.

---

## 4. Validation Results (this session)

| Check | Command | Exit Code | Result | Tested Revision |
|-------|---------|-----------|--------|-----------------|
| Repository validator | `python scripts/validate_repository.py` | 0 | PASS | `91e1859` |
| Dependency lock validator | `python scripts/check_dependency_locks.py` | 0 | PASS | `91e1859` |
| Acceptance register validator | `python scripts/validate_acceptance_register.py` | 0 | PASS | `91e1859` |
| Ruff lint | `python -m ruff check app tests alembic scripts` | 0 | All checks passed | `91e1859` |
| Python compile | `python -m compileall -q app tests alembic scripts` | 0 | PASS | `91e1859` |
| Python tests | `python -m pytest -q -p no:cacheprovider` | 0 | 975 passed, 57 skipped, 0 failed | `91e1859` |
| Exception auth tests | `python -m pytest tests/test_exception_authorization.py -q` | 0 | 36 passed | `91e1859` |
| Docker build (narration) | `docker build --pull --no-cache --build-arg OCI_REVISION=15cc2b7` | 0 | BUILD SUCCESS | `91e1859` |
| `reproducible_image.py` | On `docker save` output | 0 | Digest `efbb287b...` produced | `91e1859` |
| Config digest (local `--no-cache`) | `sha256:fd20f2b6794c899057955ed9c36f1e219c8a3be2c91ebd28f30cbbb8bf8c1eff` | — | != exception-bound `9c08ae89...` | `91e1859` |
| Gate fail-closed (draft, no key) | `scripts/validate_security_exceptions.py --trivy canonical.trivy.json --exceptions docs/reviews/security-exceptions-pending.yaml --oci-revision 15cc2b7 --signing-key-file /nonexistent` | 1 | FAIL-CLOSED: no `active:` block, no key → gate blocks | `91e1859` |

Not run (require CI/GitHub secrets):
- CI `secrets-sbom-containers` job on `91e1859` (previously FAILED at narration gate)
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
| Security decision readiness | BLOCKED | Image identity mismatch; owner signature required for CI-produced identity |
| Release readiness | BLOCKED | Production deployment blocked by narration security gate (fail-closed) |

---

## 7. Remaining Owner Approvals (in order)

1. **Configure `EXCEPTION_SIGNING_KEY`** — GitHub repository/environment secret; required for any exception to pass the gate.
2. **Run CI to capture actual image identity** — CI `secrets-sbom-containers` job produces the narration image config digest; capture it from Trivy `Metadata.ImageID`.
3. **Sign new `active:` exception** — `scripts/author_exception_record.py sign` with `EXCEPTION_SIGNING_KEY`, bound to CI's actual config digest and layer DiffIDs, OCI revision `15cc2b7`, 50 HIGH findings. A draft bound to canonical digest `sha256:b3b2cbd8...` exists at `docs/reviews/security-exceptions-pending.yaml` (50 findings, expires `2027-01-04T23:59:59Z`) as a template.
4. **Activate exception** — Place signed `active:` block in `docs/reviews/security-exceptions.yaml`; commit to `main`.
5. **Re-run CI** — Confirm `secrets-sbom-containers` narration gate PASS.
6. **Production deployment** — NO-GO until steps 1-5 complete.

**Do NOT:** sign exceptions, activate exceptions, merge PRs, or deploy — all require owner authorization.

---

## 8. Discrepancies in Evidence

| Source | Claim | Assessment |
|--------|-------|------------|
| `security-exceptions.yaml` `active:` | Config digest `sha256:9c08ae89...` | Bound to local cached build; does not match CI or `--no-cache` local build |
| CI failure memory | Config digest `sha256:b585165e...` | CI-built identity; not yet re-verified in this session |
| Local `--no-cache` build | Config digest `sha256:fd20f2b6...` | Verified in this session; does not match exception-bound digest |
| Conclusion | Docker builds non-deterministic across environments | Owner must sign for CI's actual identity |
