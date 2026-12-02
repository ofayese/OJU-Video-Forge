# Security remediation, CI hardening and release readiness — 2026-12-02

Branch `fix/ci-security-remediation`, based on PR #78 head `07861ae`.
Host: ERE, Windows 11, Visual Studio Code Insiders. Shell: PowerShell.

## A. Repository state

| Item         | Value                                                                                |
| ------------ | ------------------------------------------------------------------------------------ |
| Starting SHA | `07861ae` (PR #78 head)                                                              |
| Ending SHA   | `f6ca1b3` (5 commits on top of `07861ae`)                                           |
| Base branch  | `fix/narration-trivy-evidence-ci` (PR #78), which is not yet in `main`               |
| New PR       | #79, base `fix/narration-trivy-evidence-ci`, head `fix/ci-security-remediation`      |
| `main` head  | `1c3b028` at start; `service` Dockerfile Kokoro change landed on `main` at `dc509eb` |
| PR #75 head  | `9bfca43` (branch `fix/kokoro-reliability`), based on `d532db7`                      |

Commits added:

1. `52d4902` fix(security): scope gitleaks allowlists to target rules
2. `ffbb612` ci(security): install scanners from pinned, checksum-verified archives
3. `deb6546` fix(security): remove unused login/ncurses packages from narration image
4. `06ab7e1` docs(governance): add S6.1 concurrent-contributor rules to AGENTS.md
5. `f6ca1b3` docs(security): consolidated remediation, CI and release-readiness report

**CI did not run on PR #79.** `ci-security.yml` triggers on pull requests whose
base is `main`; PR #79 targets the PR #78 branch, so no workflow was queued and
`gh pr checks 79` reports none. The GitHub-hosted result for this exact head is
**NOT VERIFIED** and is not claimed. It will run when PR #79 is retargeted to
`main` after #78 lands. All evidence below is local and labelled as such.

Concurrency observed: `main` moved during the session (`dc509eb`), adding a
Kokoro install to `services/narration/Dockerfile`. PR #75 predates it and would
undo it (see D).

## B. Security findings

Measured with Trivy 0.76.2 on this host, `--severity HIGH,CRITICAL`:

| Image                                                 | HIGH | CRITICAL | Total |
| ----------------------------------------------------- | ---- | -------- | ----- |
| baseline `oju-narration-hardened:candidate`           | 61   | 0        | 61    |
| remediated `ovf-narration:remediated` (rev `07861ae`) | 56   | 0        | 56    |

- **Removed:** 5 findings — `CVE-2025-69720` (ncurses-bin) and
  `CVE-2026-76642/78408/78409/78410` (login).
- **Added:** 0.
- **Requiring an owner decision:** 56 remain. Dispositions in
  `docs/reviews/residual-vulnerability-register-2026-12-02.md`: 22
  `REMEDIATION_AVAILABLE` (trixie point release, resolved by `--pull` rebuild),
  4 `UPSTREAM_FIX_PENDING` (ncurses, libsndfile — verified unfixed on the Debian
  trixie tracker), 30 proposed `NOT_RUNTIME_REACHABLE` (util-linux family,
  libacl1, perl-base — owner must confirm).
- **Prior claim corrected:** the earlier "61 → 45" is not reproducible. The
  util-linux and libx11 families cannot be removed without breaking ffmpeg and
  espeak-ng. The inventory records the measured 61 → 56 and marks the old figure
  superseded.

The narration gate still **fails closed**: running
`scripts/validate_security_exceptions.py` against the remediated image exits 1
with 56 UNAPPROVED HIGH findings. No exception was activated.

## C. CI verification

- Run `46759192208` (PR #78 head `07861ae`) fails at the narration policy step
  with 56 UNAPPROVED HIGH findings. That is the gate doing its job, not an
  infrastructure defect.
- **PR #78's gitleaks fix is defective.** A top-level `[[allowlists]]` block
  matching only on `paths` is a global path allowlist in gitleaks ≥ 8.25: the
  entire file is skipped and `condition`/`regexTarget` never run. The harness
  allowlist therefore hid any secret in `tests/test_acceptance_harness.py`. Fix
  committed as `52d4902`; verified with the pinned gitleaks 8.30.1 binary
  (broken config reports 1 finding on a tree containing a PAT and an RSA key;
  fixed config reports 3; digest false positives and the placeholder still
  clear).
- Local gitleaks over the full tree times out on large binary artefacts in the
  checkout; the probe-tree method is used instead, which is what the allowlists
  target.
- The CI workflow must be re-run on the new head to confirm the installer
  change end to end. A local green is not a hosted green.

## D. Runtime validation (PR #75)

- `tests/test_kokoro_pipeline_cache.py` and `tests/test_canary_isolation.py` on
  `9bfca43`: **36 passed** in a detached worktree
  (`git worktree add --detach`). Coverage: pipeline reuse, concurrent init,
  bounded LRU eviction, segmentation, canary env-gating and worker isolation.
- No real memory or long-run benchmark was reproduced on ERE; those are not
  claimed.
- **Regression found in PR #75:** its `services/narration/Dockerfile` removes
  the Kokoro TTS lock install and `TTS_KOKORO_MODEL_DIR`, while `main` (`dc509eb`)
  ships them. Merging PR #75 as-is deletes the working Kokoro install from the
  worker image. `app/speech_providers.py` imports `kokoro` lazily behind a
  readiness check, so it would not crash on import, but narration would fall
  back to `tts_kokoro_runtime_missing`. PR #75 must be rebased onto current
  `main` before merge, preserving the Dockerfile from `main`.

## E. Governance

`AGENTS.md` now contains section 6.1 with the twelve concurrent-contributor
rules the brief requires, plus the re-run-tests-after-reconciliation clause. No
competing instruction document was created.

## F. Approval gates

| Gate                                       | Recommendation              | Why                                                                                                                                                                                                             |
| ------------------------------------------ | --------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| PR #78 merge                               | `OWNER_APPROVAL_REQUIRED`   | The security gate is red on 56 unapproved findings. Merging is a policy decision, not a technical one. The gitleaks defect it ships is fixed on this branch, so merge #78 together with (or after) this branch. |
| Security remediation changes (this branch) | `OWNER_APPROVAL_REQUIRED`   | Measured 61 → 56 with functional verification; remaining 56 need an owner disposition or a scoped, owner-signed exception.                                                                                      |
| CI installer hardening                     | `GO` (merge requires owner) | Pinned, checksum-verified install; tests assert the trust properties; workflow YAML validates.                                                                                                                  |
| PR #75 merge                               | `NO-GO` as-is               | Would regress Kokoro in the worker image. Rebase onto current `main` first, then re-run tests and security.                                                                                                     |
| Production deployment                      | `NO-GO`                     | Required security control (the narration gate) fails; ADRs remain Proposed; backup restoration NOT TESTED.                                                                                                      |

## G. Final classification

`SECURITY_REMEDIATION_PENDING_OWNER`

The remediation is implemented and measured, but 56 HIGH findings remain and an
owner must decide whether to accept them (exception) or wait for the trixie
point release. `RELEASE_READY` is not claimed: the gate fails and mandatory
approvals are outstanding.
