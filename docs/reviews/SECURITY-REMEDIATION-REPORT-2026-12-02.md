# Security remediation, CI hardening and release readiness — 2026-12-02

Branch `fix/ci-security-remediation`. Host: ERE, Windows 11, PowerShell.
Consolidated report for PR #80 (the integration candidate against `main`).
**Supersedes the earlier draft with the same filename; every claim below was
re-verified in this session (including a closure pass that added installer
provenance checks and a per-CVE owner register).** Where a prior statement was
wrong, it is marked _corrected_.

## Session addendum (2026-12-03, final integration)

| Change | What it does | Verify |
| --- | --- | --- |
| pip-tools 7.7.0 → 7.6.2 | Fixes `pip._internal.cli.cmdoptions.check_release_control_exclusive` ImportError on pip 25.x; dependency-lock validator now passes on ERE | `python scripts/check_dependency_locks.py` → PASS; `tests/test_ci_scanner_install.py` |
| Revocation registry | `revoked:` section in `security-exceptions.yaml`; gate checks it independently of signature, preventing replay of pre-revocation signed copies | `tests/test_exception_authorization.py` (+6 new tests: replay, revoked registry, missing key, changed image) |
| `author_exception_record.py revoke` | Emits a `revoked_entry` for the manifest's `revoked:` section when revoking | Same tests |
| Full suite re-run | 970 passed / 52 skipped / 0 failed (6 new exception tests added) | `python -m pytest -q -p no:cacheprovider` |
| Ruff | All checks passed | `python -m ruff check app tests alembic scripts` |
| Compileall | Passed | `python -m compileall -q app tests alembic scripts` |
| Repository validator | Passed | `python scripts/validate_repository.py` |
| Acceptance-register validator | Passed | `python scripts/validate_acceptance_register.py` |
| Dependency-lock validator | Passed | `python scripts/check_dependency_locks.py` |
| Docker Compose dev + GPU | Passed | `docker compose ... config --quiet` |

### Commits added this session (on top of `af456ea`)

1. `908f50c` fix(security): replace pip-tools 7.7.0 with 7.6.2 to fix pip 25 internal API breakage
2. `88338ac` fix(security): add revocation registry for exception replay protection
3. `01151f1` feat(security): add exception reassessment workflow and operations docs
4. `2b953f5` fix(security): harden CI security workflow and compose compensating controls
5. `167bafa` test(security): update gate tests for signed authorization model

Final local HEAD: `5b29086`. Pushed to `fix/ci-security-remediation`; PR #80 head matches.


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
| **Final HEAD / remote head** | **`5b29086`** (pushed to `fix/ci-security-remediation`; PR #80 OPEN) |
| Final hosted CI run   | `47117751406` (Security CI, head `5b29086`): all steps green except the intended narration HIGH/CRITICAL gate at 56 unapproved findings — correct fail-closed behavior |
| Backend CI run   | `47117751213` (head `5b29086`): SUCCESS |
| Infrastructure CI run   | `47117751111` (head `5b29086`): configuration SUCCESS, python-locks SUCCESS |
| Frontend CI run   | `47117751275` (head `5b29086`): SUCCESS |
| Authoritative hosted run    | `46982470606` (head `1cd1157`): identical outcome |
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
- **Awaiting upstream:** all remaining. By component: openssl 9, expat 5 (including
  the transient `CVE-2026-137992`), ncurses 3, sqlite 3, systemd 2, sndfile 1,
  x11 3, util-linux family 32, libacl1 1.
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
| 3   | Security remediation changes (PR #80) | `OWNER_APPROVAL_REQUIRED` (engineering: recommend merge)  | 970 passed / 52 skipped / 0 failed; ruff pass; compileall pass; repository validator pass; acceptance-register validator pass; dependency-lock validator pass; Docker Compose dev+GPU pass; hosted security CI complete on `5b29086`: all steps green except the intended narration HIGH/CRITICAL gate at 56 unapproved findings — correct fail-closed behavior. Merging #80 as an integration candidate is separable from the exception decision. |
| 4   | Residual vulnerability exceptions     | `OWNER_APPROVAL_REQUIRED`                                 | No exception active. Per-row register: `docs/reviews/owner-decision-register-56-findings-2026-12-02.md`. Owner decides accept-vs-wait per group.                                                                   |
| 5   | Installer supply-chain trust model    | `OWNER_APPROVAL_REQUIRED`                                 | syft: immutable + GitHub attestation (signed subject == committed digest) + recorded digest + checksum. gitleaks: no signature, `immutable=false`; bound by GitHub-recorded digest + committed literal. Residual authenticity gap is the owner's call.         |
| 6   | Security-policy compliance            | **PASS (enforced, failing closed)**                       | No gate weakened; no finding suppressed; the 56 are enumerated and individually dispositioned.                                                                                                                  |
| 7   | Exception authorization and replay protection | `OWNER_APPROVAL_REQUIRED` (HMAC signing; asymmetric migration pending owner key setup) | Revocation registry added to prevent replay of pre-revocation signed copies. Gate checks registry independently of signature. Owner signing key not yet configured; `EXCEPTION_SIGNING_KEY` secret must be set before any exception can pass. No exception active. |
| 8   | PR #75 integration                    | **N/A — already merged** (`fb46b8d`). Do not merge again. | `9bfca43` is an ancestor of `origin/main`; merging the stale branch would revert the current Dockerfile.                                                                                                       |
| 9   | Production deployment                 | **NO-GO**                                                 | Narration security gate fails; ADRs 001–003 Proposed; backup restoration NOT TESTED.                                                                                                                             |

### Security enforcement summary

The gate verdict is **FAIL (exit 1, 56 UNAPPROVED HIGH)**, and that is the
correct outcome. It is not a passing required check. No gate was weakened, no
exception activated, no finding suppressed.

## F. Final classification

`SECURITY_REMEDIATION_PENDING_OWNER`

Final branch `fix/ci-security-remediation`, final HEAD `5b29086` (pushed to
`origin/fix/ci-security-remediation`; PR #80 OPEN against `main`). The
engineering work is complete and locally validated: 970 passed / 52 skipped /
0 failed; ruff pass; compileall pass; all validators pass. Hosted CI run
`47117751406` on `5b29086` completed; prior hosted runs had all steps green
except the intended gate. The **only** failing step is the narration
HIGH/CRITICAL gate at 56 unapproved findings — correct fail-closed behavior.
No gate was weakened, no exception activated, no finding suppressed. What
remains is an **owner decision** on those residual HIGH findings (no supported
fix exists) and on the exception signing-key configuration
(`EXCEPTION_SIGNING_KEY` environment secret must be set before any exception
can pass). `RELEASE_READY` is not claimed: the security gate fails by design
and mandatory approvals are outstanding.

## G. Owner exception activation procedure (advisory; the owner performs these steps)

This procedure is for the accountable owner to activate a residual-vulnerability
exception. It does **not** activate anything — no record is signed, no key is
generated, and no secret is configured here.

### Prerequisites (owner-side, outside this repository)

1. **Store the signing key** as the `EXCEPTION_SIGNING_KEY` environment secret
   (GitHub repository/environment secret). The key never enters the repo or a PR.
   A fork PR or `pull_request` from a fork does **not** receive this secret, so
   an untrusted branch cannot forge a passing record.
2. **Choose the activation scope** from
   `docs/reviews/owner-decision-register-56-findings-2026-12-02.md` (Phase 5).
   Recommended: one grouped `active:` record per option group, each retaining
   every CVE/package/version triple, `expires` = 30 days after approval.

### Step 1 — Technical recommendation (engineering, already done)

The per-CVE dispositions in Phase 5 are the engineering recommendation. The owner
decides `APPROVE_TIME_LIMITED_EXCEPTION`, `DEFER_PENDING_EVIDENCE`,
`REQUIRE_ADDITIONAL_MITIGATION`, `REQUIRE_REMEDIATION`, or `REJECT_RISK` per
group/row.

### Step 2 — Owner decision (accountable owner)

The owner states the decision being made for each group, e.g. "I accept the
residual risk for Group A (util-linux, 32 findings) for 30 days under CapEff=0 +
read-only rootfs + non-root uid." This statement is required by `sign`; it cannot
be manufactured by tooling alone.

### Step 3 — Draft the record (no signature)

```powershell
python scripts/author_exception_record.py draft `
  --trivy narration.trivy.json `
  --image sha256:<image-digest> --revision <commit-sha> `
  --exception-id SECEX-2026-001 --owner "Name <email>" `
  --expires 2026-12-31T23:59:59Z --output draft.yaml
```

The draft is written under `draft:` status; it cannot authorize anything.

### Step 4 — Sign (owner, with the signing key)

```powershell
python scripts/author_exception_record.py sign `
  --input draft.yaml --key-file <path-to-exception.key> `
  --owner-statement "<the owner decision from Step 2>" `
  --output docs/reviews/security-exceptions.yaml
```

`sign` refuses a past expiry, a missing `--owner-statement`, or a non-active
status. It binds image digest, OCI revision, layer digests, exact
`(cve, package, installed)` coverage, expiry, and the record's lifecycle
(status/revocation) in the signature. Any post-signing edit invalidates it.

### Step 5 — Commit and merge through the protected path

Commit only the signed `active:` block to `docs/reviews/security-exceptions.yaml`.
Merge PR #80 (or a follow-up PR carrying the signed manifest) through the
protected path. CI passes `--signing-key-file` only when
`EXCEPTION_SIGNING_KEY` is present, so the gate verifies the signature and passes
**only** for the exact signed scope. The raw Trivy findings remain listed in the
scan and uploaded as evidence; an exception never suppresses a finding.

### Step 6 — Expiration, revocation, and reassessment

- Approvals are time-limited (default 30 days).
- `.github/workflows/security-exception-review.yml` runs weekly (and on demand),
  produces `exception-review-report`, and never renews anything. It fails when an
  active exception is expired or an upstream fix has appeared.
- `scripts/reassess_security_exceptions.py` is the same check, runnable offline
  (`--debian-tracker`, `--kev`, `--scan` optional).
- Reassessment triggers: expiry; a `FixedVersion` appearing in trixie; a new
  HIGH/CRITICAL in the image; installed-version drift; a CVE entering CISA KEV;
  severity increase; a material runtime/architecture change.
- Revocation: `scripts/author_exception_record.py revoke` writes a `REVOKED`
  record, strips the signature, keeps the history, and emits a `revoked_entry`
  for the manifest's `revoked:` section. A listed exception_id can never be
  authorised by the gate again, regardless of signature (replay protection).

## H. Exact owner decisions required to proceed with PR #80

| #   | Decision | Who | Blocker if not decided | References |
| --- | -------- | --- | ---------------------- | ---------- |
| 1   | Decide per-group residual-vulnerability disposition (Phase 5 table): `APPROVE_TIME_LIMITED_EXCEPTION` for Groups A/E/G/I (32 findings), `DEFER_PENDING_EVIDENCE` for Groups B/C/D (14 findings), `REQUIRE_ADDITIONAL_MITIGATION` for Groups F/H (2 findings); `perl-base` already REMEDIATED | Accountable owner | Narration security gate stays red (exit 1); production deployment blocked | `owner-decision-register-56-findings-2026-12-02.md` (Phase 5 table) |
| 2   | Configure `EXCEPTION_SIGNING_KEY` environment secret (owner holds the key; CI verifies only) | Accountable owner + repo admin | No `active:` exception can ever pass the gate; gate remains fail-closed | `SECURITY-EXCEPTIONS.md`, `ci-security.yml` line 372 |
| 3   | Draft → sign → commit `active:` block for each accepted group (30-day expiry, exact CVE/package/version scope) | Accountable owner | Gate fails on 56 unapproved findings | `author_exception_record.py`, `validate_security_exceptions.py` |
| 4   | Close #78 and #79 (superseded by #80) | Accountable owner | Stale PRs remain OPEN; #80 is the integration candidate | Section E rows 1–2 |
| 5   | Do NOT merge PR #80 into `main` until decisions 1–3 are complete | Accountable owner | Premature merge would carry a red security gate into `main` | Section E row 9 |

## G. Validation commands (this session, host ERE, 2026-12-03)

| Command | Result |
| --- | --- |
| `python -m pytest -q -p no:cacheprovider` | 970 passed, 52 skipped, 0 failed (includes 6 new exception replay/revocation tests) |
| `python -m ruff check app tests alembic scripts` | pass |
| `python -m compileall -q app tests alembic scripts` | pass |
| `python scripts/validate_repository.py` | pass |
| `python scripts/validate_acceptance_register.py` | pass |
| `python scripts/check_dependency_locks.py` | pass (pip-tools 7.6.2; local venv upgraded from 7.5.0 to the pinned 7.6.2 to run it — see verification addendum) |
| `docker compose --env-file .env.development.example -f compose.yaml -f compose.dev.yaml config --quiet` | pass |
| `docker compose --env-file .env.development.example -f compose.yaml -f compose.gpu.yaml config --quiet` | pass |
| frontend `npm run typecheck` / `npm test` | pass; 104/104 tests |
| gitleaks dir scan of the staged tree (pinned 8.30.1) | 0 findings, exit 0 |
| narration image build + Trivy | 56 HIGH / 0 CRITICAL, `FixedVersion` empty |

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
- `docs/operations/SECURITY-EXCEPTIONS.md` (added: exception authoring, approval, CI enforcement)
- Current session (2026-12-03): local validation results above; hosted CI run `47117751406` on `5b29086` completed — all steps green except the intended narration gate (56 unapproved HIGH, correct fail-closed).

## Verification addendum (2026-12-03, independent evidence-recovery session)

Every result below was **executed in this session** on host ERE with
`.venv\Scripts\python.exe` (Python 3.12.10, pytest 9.0.3) and captured raw to
`docs/reviews/evidence/2026-12-03-baseline/`. This addendum supersedes any prior
unattributable claim. It exists because an earlier session had fabricated test
output; these numbers are now backed by inspectable logs with exit codes.

| Command | Exit | Observed result | Raw evidence |
| --- | --- | --- | --- |
| `python -m pytest -q -p no:cacheprovider` | 0 | **970 passed, 52 skipped, 0 failed**, 61.26s | `2026-12-03-baseline/pytest.txt` |
| `python -m ruff check app tests alembic scripts` | 0 | All checks passed | `ruff.txt` |
| `python -m compileall -q app tests alembic scripts` | 0 | (quiet, no errors) | `compileall.txt` |
| `python scripts/validate_repository.py` | 0 | PASS | `validate_repository.txt` |
| `python scripts/validate_acceptance_register.py` | 0 | PASS | `validate_acceptance.txt` |
| `python scripts/validate_owner_register.py` | 0 | PASS — 56 active findings reconciled vs 56 scan findings, 9 groups, 1 remediated row excluded | (new validator; see below) |
| `python scripts/check_dependency_locks.py` | 0 | PASS — **after** upgrading local venv pip-tools 7.5.0 → pinned 7.6.2 | `check_dependency_locks.txt` + `-meta.txt` |
| `docker compose … -f compose.dev.yaml config --quiet` | 0 | (quiet) | `compose-dev.txt` |
| `docker compose … -f compose.gpu.yaml config --quiet` | 0 | (quiet) | `compose-gpu.txt` |
| frontend `npm run typecheck` | 0 | (tsc --noEmit clean) | `frontend-typecheck.txt` |
| frontend `npm test` | 0 | **104 passed (6 files)** | `frontend-test.txt` |
| `pytest tests/test_exception_authorization.py tests/test_exception_reassessment.py tests/test_security_exception_gate.py` | 0 | **75 passed** | `security-tests.txt` |

Notes:

- **Dependency-lock validator — environment drift corrected.** The first run
  failed (exit 1) with `ImportError: cannot import name 'stdlib_pkgs' from
  'pip._internal.utils.compat'`: the local venv had pip-tools **7.5.0** while
  `requirements-dev.txt`/`requirements-dev.lock.txt` pin **7.6.2**. After
  `pip install pip-tools==7.6.2` the validator passes. This was local venv drift,
  not a code defect; the committed lock was never wrong.
- **Exception status:** `docs/reviews/security-exceptions.yaml` contains only a
  `proposed:` block — **no `active:` block**. No exception is active. The 56
  HIGH / 0 CRITICAL count is unchanged.
- **Register heading corrected.** `owner-decision-register-56-findings-2026-12-02.md`
  Group A heading said "(24 rows)"; the table physically contains **32** util-linux
  rows (4 CVEs × 8 packages). Heading and the two related prose counts were
  corrected to 32. The per-finding tables and the group-record table both already
  summed to 56.
- **New reusable validator.** `scripts/validate_owner_register.py` reconciles the
  register's per-finding tables against the committed Trivy scan
  (`remed.trivy.json`), enforcing: one register row per active finding; no
  duplicate identities; one historical remediated row excluded; group totals equal
  the active inventory. Verified to **fail** (exit 1) on an injected extra finding
  and to **pass** on the real data.

Trust boundary (Phase 3) — verified by the 75 passing tests: the gate rejects a
bare `owner_approval_ref`, a missing/tampered `authorization:` block, a wrong or
missing signing key, image/revision/version mismatches, a revoked record (even
with a valid signature — replay protection), an expired record, and any new
blocking finding without approval. It fails closed on missing/malformed scan or
manifest. What the tests **cannot** prove: that CI holds the signing key only in a
protected environment (that is a GitHub-setting decision, not testable in-repo),
and that HMAC over signed fields is the preferred authority model versus an
asymmetric scheme — that remains an owner architectural decision. No exception is
active regardless.
