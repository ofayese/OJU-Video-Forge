# CI Security Fallback Review — `secrets-sbom-containers`

**Workflow:** `.github/workflows/ci-security.yml` → job `secrets-sbom-containers`
**Trigger reviewed:** Dependabot (repo secrets unavailable) and normal push/PR.
**Date:** 2026-12-07

## Conclusion: PASS — the fallback does not weaken the gate

The Dependabot-triggered run cannot read repository secrets, so the GHCR login is
skipped and the narration image may be pulled unauthenticated, or (if the pull
fails) rebuilt from source. The review confirms each required property holds,
and negative tests pin the ones that can be exercised in isolation.

| #   | Property                                                                 | Evidence                                                                                                                                                                     | Verdict |
| --- | ------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- |
| 1   | Missing GHCR credentials do not expose secrets                           | Login is attempted **only** when `GHCR_TOKEN` is non-empty; otherwise it prints an INFO line and continues. No secret is echoed.                                             | PASS    |
| 2   | Fallback does not auto-approve a different image                         | After pull **or** source build, `ACTUAL_CONFIG` must equal the pinned `NARRATION_EXPECTED_CONFIG` (`sha256:b3b2…f14e4`); mismatch → exit 1.                                  | PASS    |
| 3   | A source rebuild with a different config digest fails the exception gate | Source build normalizes via `reproducible_image.py`, then the config-digest check (line 327) and the `--oci-revision 15cc2b7` identity step both fail-closed on any change.  | PASS    |
| 4   | New HIGH/CRITICAL remain blocking without valid authorization            | `validate_security_exceptions.py` blocks every HIGH/CRITICAL not covered by an unexpired, revoked-clear, image+revision+layer-bound, owner-signed exception.                 | PASS    |
| 5   | SBOM generation still runs                                               | `syft dir:.` and per-image SBOM steps are independent of GHCR login; `if: always()` for the source SBOM.                                                                     | PASS    |
| 6   | Trivy scanning still runs                                                | API/worker/docling scans build from source (no registry dependency); narration scan runs on the pulled-or-built artifact with `--exit-code 0` and the blocking gate decides. | PASS    |
| 7   | Secret scanning still runs                                               | gitleaks scans `dir .` independent of GHCR; fails the job on any finding.                                                                                                    | PASS    |
| 8   | Exception expiration/revocation enforced                                 | `verify_active` checks `expires`, `revoked`, status, owner approval; `verify_revocation_registry` blocks replayed signed copies.                                             | PASS    |
| 9   | Main and Dependabot preserve trust boundaries                            | Fork/Dependabot runs get no `EXCEPTION_SIGNING_KEY`; the gate then fails closed ("no verification key"). Same-repo push may have it; PRs from forks never do.                | PASS    |

## Negative tests added (this review)

`tests/test_security_exception_gate.py` (all pass):

- `test_missing_signing_key_fails_closed_even_with_active_exception` — a
  Dependabot/fork run (no `EXCEPTION_SIGNING_KEY`) can never authorise an
  exception even if the record claims `APPROVED_ACTIVE`.
- `test_repo_digest_identity_mismatch_blocks` — a rebuilt image under the same tag
  (different RepoDigest) is rejected by an exception naming the old digest.
- `test_repo_digest_matches_approved_identity_passes` — control: the same image
  named by its RepoDigest is authorised.
- `test_revoked_registry_blocks_replayed_signed_copy` — a previously signed copy
  restored after revocation stays blocked.

## Residual notes (not defects)

- The narration identity gate is pinned to `EXPECTED_REVISION: 15cc2b7` and
  `--oci-revision 15cc2b7`. A source-build fallback only passes if it reproduces
  that exact approved revision; otherwise it fails closed. This is correct: the
  fallback cannot smuggle a differently-configured build past the gate.
- No workflow change was required; the existing logic already satisfies every
  property above. The tests added here make the properties explicit and
  regression-guarded.
