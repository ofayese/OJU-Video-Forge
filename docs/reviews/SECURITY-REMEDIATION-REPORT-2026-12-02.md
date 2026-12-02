# Security remediation, CI hardening and release readiness — 2026-12-02

Branch `fix/ci-security-remediation`. Host: ERE, Windows 11, PowerShell.
Consolidated report for PR #80 (the integration candidate against `main`).
**Supersedes the earlier draft with the same filename; every claim below was
re-verified in this session.** Where a prior statement was wrong, it is marked
_corrected_.

## A. Repository state

| Item                        | Value                                                                     |
| --------------------------- | ------------------------------------------------------------------------- |
| Repository                  | `c:\Users\akoso\src\OJU-Video-Forge` (worktree of the same repo)          |
| Starting HEAD               | `d74976b` (local merge of `origin/main` into PR #79, unpushed)            |
| Remote PR #79 head at start | `263328d`                                                                 |
| Ending HEAD | `24c7f2a` (pushed; validated by run `46934707611`) |
| `origin/main` at end        | `36e850a` (PR #77 merged)                                                 |
| Working tree                | clean apart from ignored scan artefacts                                   |
| Remotes                     | `origin` = `ofayese/OJU-Video-Forge`                                      |

PR states (queried via `gh` this session):

| PR  | Title                               | State                              | Base                              |
| --- | ----------------------------------- | ---------------------------------- | --------------------------------- |
| #75 | Kokoro narration reliability        | **MERGED** (`fb46b8d`, via PR #77) | `main`                            |
| #78 | CI security evidence repair         | **OPEN**                           | `main`                            |
| #79 | Security remediation                | OPEN                               | `fix/narration-trivy-evidence-ci` |
| #80 | Integration candidate (this branch) | OPEN                               | `main`                            |

Concurrent changes encountered: `origin/main` had advanced to `36e850a`
(PR #77), which merged PR #75. No other agent moved `fix/ci-security-remediation`
between fetch and push; every push was a fast-forward.

### Commits added this session

1. `bebe7a5` fix(security): make the tracked tree pass gitleaks and close the allowlist gaps
2. `f2b4467` docs(security): re-measure narration image and record verified dispositions
3. `7277f6c` docs(security): validate the CI installer trust model and its authenticity gap
4. `7f31a89` test(narration): guard the Kokoro runtime and prove real synthesis in the image
5. `13c95fa` test(validation): record the local suite and the gate verdict
6. `661d237` fix(security): make the secret scan clean on Linux, not just Windows
7. `24c7f2a` docs(security): consolidated report with the hosted run and owner decisions

## B. CI security

### Gitleaks correction

- The PR #78 defect is real: in gitleaks ≥ 8.25 a top-level `[[allowlists]]`
  block matching only `paths` is a **global path allowlist** that skips the whole
  file. Demonstrated with the pinned 8.30.1 binary: the scoped block suppresses
  the placeholder on line 1 and still reports a distinct secret on line 2; the
  path-only block reports "no leaks found".
- The corrected config remains present and is now **stronger**:
  - every block sets `targetRules`;
  - `tests/test_gitleaks_allowlist.py` fails if any block is path-only
    (mutation-verified: removing `targetRules` fails the test);
  - a test proves a distinct secret in an allowlisted file is still detected;
  - a test proves a Trivy report at an unlisted path is still scanned.
- _Corrected:_ `main` itself failed its own scan (4 findings: three image
  digests and the placeholder) because PR #78's allowlists never reached `main`.
- _Corrected:_ the PR #79 candidate also failed its own scan (16 findings), all
  from paths the allowlist did not name plus two self-detections in the test.

### GitHub-hosted validation

**Run `46934707611`, head `24c7f2a` (the final commit on this branch), event
`workflow_dispatch`, PR #80.** An earlier run, `46934021833` on `661d237`,
produced the same table; both are on the branch's history and both fail only at
the policy gate.

| Step                                             | Result                                                          |
| ------------------------------------------------ | --------------------------------------------------------------- |
| Install pinned, checksum-verified scanners       | success                                                         |
| Scan tracked source for secrets                  | success — **no leaks found**                                    |
| Generate CycloneDX dependency inventory          | success                                                         |
| Build API, worker, narration, docling images     | success                                                         |
| Image-specific SBOMs                             | success                                                         |
| Trivy API / worker / docling scans               | success                                                         |
| Capture narration vulnerability report           | success                                                         |
| Verify narration image identity and OCI revision | success — OCI revision + layer digests verified                 |
| Capture runtime security controls                | success                                                         |
| Scan Docling image                               | success                                                         |
| **Enforce narration HIGH/CRITICAL policy**       | **failure — `FAIL: 56 blocking findings, no active exception`** |
| Upload container-security-evidence artifact      | success (3,005,107 bytes)                                       |
| Assess container configuration                   | success                                                         |

The 56 UNAPPROVED HIGH findings are listed individually in the job log
(e.g. `CVE-2026-107494 libssl3t64==3.5.9-1~deb13u1`). **The gate fails closed
and exit code 1 is the correct result** — this is a security-policy failure, not
a passing required check.

> Note on triggers: on this repository, `pull_request` and `push` did not create
> runs; validation was obtained with `workflow_dispatch` on the exact head SHA.
> That is a legitimate manual validation trigger, not a bypass: the same workflow,
> the same commit, no edits to the gate.

## C. Vulnerability remediation

### Counts, measured on this branch and confirmed hosted

| Image                                                             | HIGH   | CRITICAL |
| ----------------------------------------------------------------- | ------ | -------- |
| original baseline `oju-narration-hardened:candidate` (2026-12-01) | 61     | 0        |
| previous baseline `ovf-narration:remediated` (rev `07861ae`)      | 56     | 0        |
| **rebuilt `ovf-narration:phase2-baseline` (rev `bebe7a5`)**       | **56** | **0**    |
| hosted CI, rev `661d237`                                          | 56     | 0        |

- **Remediated (earlier change, retained):** 5 findings —
  `CVE-2025-69720` (ncurses-bin) and `CVE-2026-76642/78408/78409/78410` (login).
- **Remediated this session:** 0. No supported upgrade reduces the count, and
  that is _measured_, not assumed: the pinned base digest equals the live
  registry digest; `apt-cache policy` shows every package already at the archive
  candidate; `apt-get -s upgrade` would touch only `login.defs`, `passwd`,
  `libzstd1` (no HIGH); `FixedVersion` is empty for all 56.
- **Still fixable today:** 0. _The earlier "22 REMEDIATION_AVAILABLE" category is
  superseded_ — those fixes are not in the published archive.
- **Awaiting upstream:** all 56. Break down by component (see the register):
  openssl 9, expat 4, ncurses 3, sqlite 3, systemd 2, sndfile 1, x11 3,
  util-linux family 24, libacl1 1, perl-base 1.
- **Proposed for exception:** 0 activated. The register grades confidence per
  component — openssl and libsndfile are **reachable**, libacl1 is demonstrably
  unlinked, util-linux and libx11 are not linked by ffmpeg/espeak-ng.

## D. Kokoro reliability

- **Dockerfile reconciliation:** PR #75 was already merged; nothing to rebase.
  Both `services/narration/Dockerfile` and `Dockerfile.ffmpeg-hardened` carry
  Kokoro. A new guard (`tests/test_narration_kokoro_presence.py`, 5 tests)
  fails if either drops the TTS lock, `TTS_KOKORO_MODEL_DIR`, the hashed
  `en_core_web_sm` wheel, the non-root user, or the `kokoro==` pin. Mutation-
  verified against the PR #75 regression.
- **Actual runtime, built image, read-only / cap-drop ALL / uid 10001:**
  - real synthesis: **6.0 s WAV in 5.93 s**, 22050 Hz, 264,678 bytes;
  - second synthesis reuses the pipeline (1.13 s, initializations still 1);
  - reliability probe **5/5**: cache reuse, bounded LRU, 6-thread concurrent
    init → 1 pipeline, segmentation (max 399 ≤ 400), cancellation stops synthesis;
  - `kokoro 0.9.4` / `torch 2.15.0+cpu` / `soundfile 0.14.0` import in the image.
- **Memory:** peak RSS ≈ 2.6 GB for the CPU torch process after the probes.
  This is a footprint figure, **not** an endurance benchmark; no sustained
  multi-minute loop was run.

## E. Approval decisions

| #   | Item                                  | Recommendation                                            | Evidence                                                                                                                                                                                                       |
| --- | ------------------------------------- | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | PR #78 integration                    | **NO-GO as-is**                                           | It remains OPEN against `main` and still carries the **unscoped** allowlist. Its content is superseded by PR #80, which has the scoped config and passes the hosted secret scan. Merge #80 instead; close #78. |
| 2   | PR #79 integration                    | **NO-GO as-is**                                           | PR #79 targets the PR #78 branch, so CI never runs on it. PR #80 is the same work against `main` with hosted evidence.                                                                                         |
| 3   | Security remediation changes (PR #80) | `OWNER_APPROVAL_REQUIRED`                                 | Engineering validation passes (910 tests, hosted steps green); the security gate fails on 56 UNAPPROVED HIGH. That is a policy decision the owner must make.                                                   |
| 4   | Residual vulnerability exceptions     | `OWNER_APPROVAL_REQUIRED`                                 | No exception is active. The register gives graded per-component evidence; the owner decides accept-vs-wait.                                                                                                    |
| 5   | Installer supply-chain trust model    | `OWNER_APPROVAL_REQUIRED`                                 | Integrity is proven for both tools; **authenticity is proven only for syft** (Sigstore verified). gitleaks is checksum-only against a mutable release.                                                         |
| 6   | PR #75 integration                    | **N/A — already merged** (`fb46b8d`). Do not merge again. | `9bfca43` is an ancestor of `origin/main`; merging the stale branch would revert the current Dockerfile.                                                                                                       |
| 7   | Production deployment                 | **NO-GO**                                                 | The narration security gate fails; ADRs 001–003 remain Proposed; backup restoration NOT TESTED.                                                                                                                |

### Security enforcement summary

The gate verdict is **FAIL (exit 1, 56 UNAPPROVED HIGH)**, and that is the
correct outcome. It is not a passing required check. No gate was weakened, no
exception activated, no finding suppressed.

## F. Final classification

`SECURITY_REMEDIATION_PENDING_OWNER`

The engineering work is complete and hosted-verified: the secret scan passes on
the exact commit, the installer is proven fail-closed, Kokoro is proven with real
synthesis, and the image is proven functional under hardened runtime. What
remains is an **owner decision** on 56 residual HIGH findings that have no
supported fix, and on the gitleaks authenticity gap. `RELEASE_READY` is not
claimed: the security gate fails and mandatory approvals are outstanding.

## Evidence index

- `docs/reviews/evidence/2026-12-02-gitleaks-allowlist/` — allowlist proof,
  before/after scans, `pytest-full.txt`, installer trust validation, negative probe
- `docs/reviews/evidence/2026-12-02-trixie-remediation/` — fix availability,
  reachability probes, runtime functional + reliability output, gate output,
  `baseline-summary.json`
- `docs/reviews/evidence/2026-12-02-kokoro/` — `kokoro-state.json`,
  real-synthesis and reliability probes and their output
- `docs/reviews/evidence/2026-12-02-github-run/run-46934021833.json`
- Hosted run `46934707611` (head `24c7f2a`): same step outcomes, same gate verdict
- `scan_artifacts/` — `phase2-baseline.trivy.json`, `sbom.cdx.json`,
  `narration-controls.json`, `narration-layers.json`
- `docs/reviews/residual-vulnerability-register-2026-12-02.md`
- `docs/operations/CI-INSTALLER-HARDENING-PROPOSAL.md` (trust-model validation)
