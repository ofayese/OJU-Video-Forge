# Exception Policy Proposal — Narration Worker Security Gate

Status: **PROPOSAL. NOT APPROVED. NOT ACTIVE.**
Owner approval: none recorded. The blocking gate is unchanged and remains the
only enforcement in the production workflow.

## Categories

Findings are classified from the Debian security tracker per CVE
(`docs/reviews/remediation-availability.json`), never from an empty Trivy
`FixedVersion`, and a sid/forky fix is never treated as a trixie upgrade path.

| Cat   | Definition                                                                                                           | Count | Findings                                                                                   | CVEs |
| ----- | -------------------------------------------------------------------------------------------------------------------- | ----- | ------------------------------------------------------------------------------------------ | ---- |
| **A** | No upstream fix in any release. Nothing to remediate to.                                                             | 1     | `libsndfile1` CVE-2026-37555                                                               | 1    |
| **B** | Upstream fix exists; **no supported trixie fix** (no trixie-security update, no shipped point release, no backport). | 60    | expat 4, util-linux 36, sqlite 3, openssl 6, ncurses 4, libx11 3, systemd 2, acl 1, perl 1 | 18   |
| **C** | Supported trixie fix available now.                                                                                  | **0** | —                                                                                          | —    |

Category C is empty today, so no finding is being wrongly exempted in place of
a supported fix. Category C must stay blocked until remediated; this policy
gives it no exception route at all.

## Proposed exception rules

An exception is granted only for categories **A and B**, and only when every
condition below holds. Meeting them is necessary, not sufficient — the owner
still decides.

1. **Independent reachability evidence.** The finding's component must be shown
   not to process untrusted input, or the path must be shown unreachable, by
   linkage and code-path analysis rather than by hosting assumption.
2. **Verified compensating controls.** User 10001, `CapEff`/`CapBnd` zero,
   `NoNewPrivs=1`, seccomp mode 2, read-only rootfs, `noexec` tmpfs, Kokoro
   mount `:ro`, internal-only networks, memory/pids limits. The gate re-verifies
   these on every run; a regression voids the exception.
3. **Explicit owner approval.** `status: approved` plus a non-empty
   `owner_approval_ref`. A `proposed:` block is never honoured.
4. **Maximum 30-day expiry.** Hard ceiling, no renewal by inaction.
5. **Mandatory reassessment when a supported fix appears.** The gate blocks the
   moment Trivy reports a `FixedVersion` for an exempted CVE (`FIX-AVAILABLE`).
6. **Immediate revocation on material exposure change.** Any new HIGH/CRITICAL,
   installed-version drift, image/layer/revision change, control regression, or
   KEV listing voids the exception automatically.
7. **Exact binding.** Image digest, OCI revision, layer DiffIDs, and
   `(cve, package, installed_version)` per finding. Coverage is never matched on
   `(cve, package)` alone.

## Why category B should not be blanket-exempted

60 findings have a fix that exists but is not yet in trixie. Two consequences:

- The exception would be large and mostly unrelated to narration. Only 14 of the
  60 are on a narration-linked component (expat 4, sqlite 3, openssl 6,
  libsndfile is category A). util-linux alone is 36 findings whose binaries the
  worker never invokes.
- 15 of them can be removed instead of exempted (`remediation-options.json`
  option O6), taking 61 → 46 without any exception at all. Preferring removal
  over exemption reduces the approved risk surface.

The recommended sequence is therefore: remove what is removable, then exempt the
remainder — with the owner knowing the remainder is 46, not 61.

## What this policy does not do

- It does not make the scanner informational; the scan still records all 61.
- It does not let an approved exception change the scan output — only the
  effective blocking set.
- It does not approve anything. Category C has no exception path.

## Non-goals / rejected

- Mixing sid or forky packages into the trixie image.
- Mass-upgrading to reduce a scanner count.
- Treating a sid fix as a trixie remediation.
