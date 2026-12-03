# Security remediation, CI hardening and release readiness — 2026-12-02

Branch `fix/ci-security-remediation`. Host: ERE, Windows 11, PowerShell.
Consolidated report for PR #80 (the integration candidate against `main`).
**Supersedes the earlier draft with the same filename; every claim below was
re-verified in this session (including a closure pass that added installer
provenance checks and a per-CVE owner register).** Where a prior statement was
wrong, it is marked _corrected_.

## Closure-pass addendum (2026-12-02, later session)

| Change | What it does | Verify |
| --- | --- | --- |
| Installer provenance (`ci-security.yml`) | gitleaks: release-asset `digest` from the GitHub API must equal the committed literal. syft: `immutable==true` **and** a GitHub attestation whose signed DSSE subject is the committed sha256 **and** recorded digest **and** `sha256sum -c`. The attestation is signed by GitHub's attestation service, so `gh attestation verify --repo anchore/syft` cannot pass and is not used. | `tests/test_ci_scanner_install.py` (15 pass, incl. 4 negative + 1 control executed in Linux; control prints `PASS: GitHub attestation covers syft sha256:…`) |
| Gitleaks adversarial matrix | 8 scenarios (ordinary file, harness, deployment evidence, nested dir, look-alike filename, placeholder+secret, digest+secret, new file) + exit-code check | `tests/test_gitleaks_allowlist.py` (17 pass); mutation with a PR #78-style path allowlist fails 4 tests |
| perl-base removed | drops CVE-2026-9538; FFmpeg/espeak/Kokoro verified in-image | `minimization.out`, `final-minimal.out` |
| libacl1 corrected | earlier "unlinked" claim was a wrong-soname probe bug (`libacl.so.2`); coreutils/`tar`/`sed` link `libacl.so.1` | `libacl-correct.out` |
| Owner register | per-row CVE/package/version decision register | `docs/reviews/owner-decision-register-56-findings-2026-12-02.md` |
| Kokoro memory | clean peak ≈ 1.3 GB (not 2.6–3.1 GB); single-flight holds at 1/2/3/6 threads | `prod-concurrency.py` output |

## A. Repository state

| Item                        | Value                                                                     |
| --------------------------- | ------------------------------------------------------------------------- |
| Repository                  | `c:\Users\akoso\src\OJU-Video-Forge` (worktree of the same repo)          |
| Starting HEAD               | `fe7b8ea` (PR #80 source head at session start)                           |
| **Final HEAD / remote head** | **`d74b513`** (pushed to `fix/ci-security-remediation`; PR #80 MERGEABLE/CLEAN) |
| Final hosted Security run   | `47019362153` (head `d74b513`): all steps green except the intended gate  |
| Authoritative hosted run    | `46982470606` (head `1cd1157`): identical outcome                         |
| `origin/main`               | `36e850a` (PR #77 merged)                                                 |
| Working tree                | clean; scratch under ignored `.tmp-*` dirs                                |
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

**Run `46982470606`, event `pull_request`, head `1cd11571b0c8a48389b5c96c32ac7ce08b5e1160`,
post `pull_request` merge commit.** This is the final candidate after the closure
pass. Every step succeeds except the intended policy gate:

| Step                                             | Result                                                          |
| ------------------------------------------------ | --------------------------------------------------------------- |
| Install pinned, checksum-verified scanners       | **success** (recorded digest, immutability, syft attestation subject) |
| Scan tracked source for secrets                  | success — **no leaks found**                                    |
| Generate CycloneDX dependency inventory          | success                                                         |
| Build API, worker, narration, docling images     | success                                                         |
| Image-specific SBOMs                             | success                                                         |
| Trivy API / worker / docling scans               | success                                                         |
| Capture narration vulnerability report           | success                                                         |
| Verify narration image identity and OCI revision | success — `PASS: image identity and OCI revision verified`      |
| Capture runtime security controls                | success                                                         |
| Scan Docling image                               | success                                                         |
| **Enforce narration HIGH/CRITICAL policy**       | **failure — `FAIL: 56 blocking findings, no active exception`** |
| Upload container-security-evidence artifact      | success (2,948,584 bytes)                                       |
| Assess container configuration                   | success                                                         |

Earlier runs on the branch: `46939430133` (merge `f510f46` of `fe7b8ea`) and
`workflow_dispatch` `46934707611` (`24c7f2a`). The `pull_request` runs validate
the merge commit, not the source head directly; that is GitHub's behaviour, not
a gap in the change.

> First run of the hardened installer, `46980182790`, failed at the installer
> step: `gh attestation verify --repo anchore/syft` cannot pass because the
> release attestation is signed by GitHub's attestation service (not an anchore
> workflow). This was corrected in `1cd1157` (verify the signed DSSE subject
> instead) and re-run successfully in `46982470606`. The mistake is recorded
> rather than hidden because it is exactly the "verify, don't assume" step the
> task asked for.

The 56 UNAPPROVED HIGH findings are listed individually in the job log
(e.g. `CVE-2026-107494 libssl3t64==3.5.9-1~deb13u1`). **The gate fails closed
and exit code 1 is the correct result** — this is a security-policy failure, not
a passing required check.

> Note on triggers: on this repository, the `pull_request` run for `fe7b8ea` was
> `46939430133` and it checked out the **merge commit** `f510f46`. The earlier
> `workflow_dispatch` run `46934707611` checked out `24c7f2a` directly. Both are
> legitimate; neither edits the gate.

## C. Vulnerability remediation

### Counts, measured on this branch and confirmed hosted

| Image                                                             | HIGH   | CRITICAL |
| ----------------------------------------------------------------- | ------ | -------- |
| original baseline `oju-narration-hardened:candidate` (2026-12-01) | 61     | 0        |
| previous baseline `ovf-narration:remediated` (rev `07861ae`)      | 56     | 0        |
| **rebuilt `ovf-narration:phase2-baseline` (rev `bebe7a5`)**       | **56** | **0**    |
| hosted CI on `fe7b8ea` (merge `f510f46`)                          | 56     | 0        |
| **closure `ovf-narration:closure2`** (perl-base removed)          | **56** | **0**    |

- **Remediated (earlier change, retained):** 5 findings —
  `CVE-2025-69720` (ncurses-bin) and `CVE-2026-76642/78408/78409/78410` (login).
- **Remediated this closure pass:** 1 — `CVE-2026-9538` (perl-base), removed and
  re-verified functional in-image (FFmpeg/x264, ffprobe, espeak-ng WAV, python
  ssl/curses/soundfile, real Kokoro synthesis as uid 10001).
- **Why the total is still 56:** the scanner database moved between scans and
  added `CVE-2026-137992` (libexpat1, same installed version). Net 0 is a
  measurement, not a non-result; a later pull showed 55/0 again. See the closure
  log's `cve-diff`.
- **Still fixable today:** 0. `FixedVersion` is empty for all findings on the
  pinned trixie base; `apt-cache policy` shows every package at the archive
  candidate.
- **Awaiting upstream:** all remaining. By component: openssl 9, expat 4 (5 with
  the transient), ncurses 3, sqlite 3, systemd 2, sndfile 1, x11 3, util-linux
  family 24, libacl1 1.
- **Proposed for exception:** 0 activated. _Corrected:_ libacl1 is **not**
  demonstrably unlinked — the earlier probe used the wrong soname (`libacl.so.2`);
  coreutils/`tar`/`sed` link `libacl.so.1`. openssl and libsndfile remain the most
  reachable; util-linux and libx11 are not linked by ffmpeg, and Debian marks
  libx11/systemd `<no-dsa>`. Per-row detail:
  `docs/reviews/owner-decision-register-56-findings-2026-12-02.md`.

## D. Kokoro reliability

- **Dockerfile reconciliation:** PR #75 was already merged; nothing to rebase.
  Both `services/narration/Dockerfile` and `Dockerfile.ffmpeg-hardened` carry
  Kokoro. A guard (`tests/test_narration_kokoro_presence.py`, 5 tests) fails if
  either drops the TTS lock, `TTS_KOKORO_MODEL_DIR`, the hashed `en_core_web_sm`
  wheel, the non-root user, or the `kokoro==` pin.
- **Actual runtime, built image, read-only / cap-drop ALL / uid 10001:**
  - real synthesis: **6.0 s WAV**, 22050 Hz, 264,678 bytes (reproduced on both the
    pre- and post-minimization image);
  - second synthesis reuses the pipeline (initializations still 1);
  - reliability probe **5/5** at a 16 MB thread stack; at the default 8 MB stack
    the 6-thread stress case hits `OSError(ENOMEM)` on a 5.1 GB VM while still
    reporting `inits=1` (single-flight held — the failure is thread-stack +
    torch allocator memory, not the cache);
  - production shape (`UVICORN_WORKERS=1`, one job at a time): 1/2/3 concurrent
    callers each produce **1 initialization**, same object, no errors;
  - `kokoro 0.9.4` / `torch 2.15.0+cpu` / `soundfile 0.14.0` import in the image.
- **Memory:** clean peak RSS **≈ 1.3 GB** for one loaded pipeline. The earlier
  2.6–3.1 GB figure was probe accumulation across retained caches. This is a
  footprint figure, **not** an endurance benchmark; no sustained loop was run.

## E. Approval decisions

| #   | Item                                  | Recommendation                                            | Evidence                                                                                                                                                                                                       |
| --- | ------------------------------------- | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | PR #78 integration                    | **NO-GO as-is; supersede with #80**                       | #78 stays OPEN against `main` and still carries the **unscoped** allowlist. Every #78 file is present in #80 (`docs/...`, `.gitleaks.toml`, workflow, tests, lockfile); #80 passes the hosted secret scan. Recommend close #78 with a link to #80 + run `46939430133`. |
| 2   | PR #79 integration                    | **NO-GO as-is; supersede with #80**                       | #79 targets the #78 branch, so CI never runs on it. Its remaining files are present in #80; `app/speech_providers.py` and the canary files were already merged to main via #77. Recommend close #79.                  |
| 3   | Security remediation changes (PR #80) | `OWNER_APPROVAL_REQUIRED` (engineering: recommend merge)  | 927 passed / 35 skipped / 1 environmental fail; hosted steps green; gate fails on 56 UNAPPROVED HIGH. Merging #80 as an integration candidate is separable from the exception decision.                            |
| 4   | Residual vulnerability exceptions     | `OWNER_APPROVAL_REQUIRED`                                 | No exception active. Per-row register: `docs/reviews/owner-decision-register-56-findings-2026-12-02.md`. Owner decides accept-vs-wait per group.                                                                   |
| 5   | Installer supply-chain trust model    | `OWNER_APPROVAL_REQUIRED`                                 | syft: immutable + GitHub attestation (signed subject == committed digest) + recorded digest + checksum. gitleaks: no signature, `immutable=false`; bound by GitHub-recorded digest + committed literal. Residual authenticity gap is the owner's call.         |
| 6   | Security-policy compliance            | **PASS (enforced, failing closed)**                       | No gate weakened; no finding suppressed; the 56 are enumerated and individually dispositioned.                                                                                                                  |
| 7   | PR #75 integration                    | **N/A — already merged** (`fb46b8d`). Do not merge again. | `9bfca43` is an ancestor of `origin/main`; merging the stale branch would revert the current Dockerfile.                                                                                                       |
| 8   | Production deployment                 | **NO-GO**                                                 | Narration security gate fails; ADRs 001–003 Proposed; backup restoration NOT TESTED.                                                                                                                             |

### Security enforcement summary

The gate verdict is **FAIL (exit 1, 56 UNAPPROVED HIGH)**, and that is the
correct outcome. It is not a passing required check. No gate was weakened, no
exception activated, no finding suppressed.

## F. Final classification

`SECURITY_REMEDIATION_PENDING_OWNER`

Final branch `fix/ci-security-remediation`, final HEAD `d74b513` (remote head
matches). The engineering work is complete and hosted-verified on the final
commit (`47019362153`): every security step succeeds, the secret scan finds no
leaks, the installer verifies the strongest provenance each publisher offers,
the image identity and OCI revision are verified, and the **only** failing step is
the intended narration HIGH/CRITICAL gate at 56 unapproved findings. Kokoro is
proven with real synthesis and the image is proven functional under hardened
runtime. What remains is an **owner decision** on those residual HIGH findings
(no supported fix exists) and on the gitleaks authenticity gap. `RELEASE_READY` is
not claimed: the security gate fails by design and mandatory approvals are
outstanding.

## G. Validation commands (this session, host ERE, 2026-12-02)

| Command | Result |
| --- | --- |
| `python -m pytest -q -p no:cacheprovider` (with `GITLEAKS_CONTAINER` set) | 927 passed, 35 skipped, 1 failed (environmental: `test_hardened_folder_has_an_explicit_least_privilege_ace`, localized `BUILTIN\Administrators`; fails identically on unmodified `fe7b8ea`) |
| `python -m ruff check app tests alembic scripts` | pass |
| `python -m compileall -q app tests alembic scripts` | pass |
| `python scripts/validate_repository.py` | pass |
| `python scripts/validate_acceptance_register.py` | pass |
| `.venv-lockcheck\python scripts/check_dependency_locks.py` | pass (ambient venv fails on a pip/pip-tools version mismatch, not a lock change) |
| `docker compose ... config --quiet` (dev, gpu) | pass |
| frontend `npm run typecheck` / `npm test` | pass; 104/104 tests |
| gitleaks dir scan of the staged tree (pinned 8.30.1) | 0 findings, exit 0 |
| gitleaks adversarial matrix + allowlist tests | 17 pass |
| installer structural + 4 negative + 1 control | 15 pass |
| narration image build + Trivy | 56 HIGH / 0 CRITICAL, `FixedVersion` empty |
| runtime probe (read-only, cap-drop ALL, uid 10001) | uid 10001, `CapEff=0`, ffmpeg/ffprobe/x264, ssl, curses, soundfile, espeak-ng all OK |
| real Kokoro synthesis | 6.0 s WAV, 264,678 bytes, 22050 Hz; second run reuses pipeline |

Not run: production deployment, external publication, backup restoration on real
data, and the browser upload-to-download acceptance gate (all outside this task's
authorised scope).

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
