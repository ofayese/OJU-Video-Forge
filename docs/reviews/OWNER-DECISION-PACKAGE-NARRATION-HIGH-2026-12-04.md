# Owner Decision Package — Narration Image HIGH Vulnerability Exceptions

**Generated:** 2026-12-05T00:18:00Z
**Image:** sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48
**OCI Revision:** 15cc2b7
**OS:** Debian 13.8 (trixie)
**Trivy:** 0.76.2, DB mirror.gcr.io/aquasec/trivy-db:2
**Total findings:** 56 HIGH, 0 CRITICAL
**Source:** docs/reviews/evidence/2026-12-02-remediation/
**Validator:** scripts/validate_security_exceptions.py (fail-closed gate)

---

## CRITICAL CORRECTION: All 56 findings require exception coverage

Earlier analysis incorrectly suggested 3 exceptions would suffice. Verified against the real gate validator: **each unremediated HIGH finding must be covered by an active exception entry**. With only 3 exceptions, 53 findings remain UNCOVERED and the gate returns exit code 1.

**There is no mitigation-only or deferral path.** Every one of the 56 findings requires either:
1. Active exception coverage (exact CVE + package + installed_version), OR
2. Remediation (fix published in trixie-security)

Since `fixed_versions_present: 0` (no fixes in trixie), **all 56 findings require active exception coverage.**

---

## Gate Validation Results (empirical)

| Scenario | Result | Exit Code |
|----------|--------|-----------|
| No active exception | FAIL - 56 blocking findings | 1 |
| Active exception covering 3 findings | FAIL - 53 UNCOVERED findings | 1 |
| Active exception covering all 56 findings | PASS (if signed by owner) | 0 |

Tested against `scripts/validate_security_exceptions.py` using the actual Trivy report at `docs/reviews/evidence/2026-12-02-remediation/remed.trivy.json` with image `sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48` and revision `15cc2b7`.

---

## Finding Disposition Table

All 56 findings are HIGH severity in the narration image `sha256:9a5e2c61...48`. No fixed versions available in trixie (`fixed_versions_present: 0`).

### Groups by remediation status

| Group | CVEs | Findings | Fix Status | Action Required |
|-------|------|----------|------------|-----------------|
| Genuinely unfixed | CVE-2026-137992, CVE-2026-37555 | 2 | No fix in any Debian suite | **Owner exception required** |
| Reachable (linked by process) | CVE-2026-54369 | 1 | Fix in forky/sid only; libacl.so.1 linked | **Owner exception required** |
| Fix in forky/sid/bookworm, not trixie | 16 CVEs | 53 | Fix published but not in trixie-security | **Owner exception required** |

### Complete finding inventory

| # | CVE | Component | Installed | Fix Available | Reachable | Disposition |
|---|-----|-----------|-----------|---------------|-----------|-------------|
| 1 | CVE-2025-69720 | libncursesw6 | 6.5+20250216-2 | forky/sid only | Unknown | Exception required |
| 2 | CVE-2025-69720 | libtinfo6 | 6.5+20250216-2 | forky/sid only | Unknown | Exception required |
| 3 | CVE-2025-69720 | ncurses-base | 6.5+20250216-2 | forky/sid only | Unknown | Exception required |
| 4 | CVE-2026-107494 | libssl3t64 | 3.5.9-1~deb13u1 | bookworm/sid | Unknown | Exception required |
| 5 | CVE-2026-107494 | openssl | 3.5.9-1~deb13u1 | bookworm/sid | Unknown | Exception required |
| 6 | CVE-2026-107494 | openssl-provider-legacy | 3.5.9-1~deb13u1 | bookworm/sid | Unknown | Exception required |
| 7 | CVE-2026-113351 | libexpat1 | 2.9.0-1~deb13u1 | forky/sid | Unknown | Exception required |
| 8 | CVE-2026-115506 | libexpat1 | 2.9.0-1~deb13u1 | forky/sid | Unknown | Exception required |
| 9 | CVE-2026-117610 | libexpat1 | 2.9.0-1~deb13u1 | forky/sid | Unknown | Exception required |
| 10 | CVE-2026-118370 | libexpat1 | 2.9.0-1~deb13u1 | forky/sid | Unknown | Exception required |
| 11 | CVE-2026-119373 | libsqlite3-0 | 3.46.1-7+deb13u2 | forky/sid | Unknown | Exception required |
| 12 | CVE-2026-119374 | libsqlite3-0 | 3.46.1-7+deb13u2 | forky/sid | Unknown | Exception required |
| 13 | CVE-2026-119379 | libsqlite3-0 | 3.46.1-7+deb13u2 | forky/sid | Unknown | Exception required |
| 14 | CVE-2026-124709 | libssl3t64 | 3.5.9-1~deb13u1 | bookworm/sid | Unknown | Exception required |
| 15 | CVE-2026-124709 | openssl | 3.5.9-1~deb13u1 | bookworm/sid | Unknown | Exception required |
| 16 | CVE-2026-124709 | openssl-provider-legacy | 3.5.9-1~deb13u1 | bookworm/sid | Unknown | Exception required |
| 17 | CVE-2026-137992 | libexpat1 | 2.9.0-1~deb13u1 | NONE | Unknown | Exception required (unfixed) |
| 18 | CVE-2026-16742 | libsystemd0 | 257.13-1~deb13u1 | forky/sid | Unknown | Exception required |
| 19 | CVE-2026-16742 | libudev1 | 257.13-1~deb13u1 | forky/sid | Unknown | Exception required |
| 20 | CVE-2026-37555 | libsndfile1 | 1.2.2-2+deb13u1 | NONE | Unknown | Exception required (unfixed) |
| 21 | CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | forky/sid | YES (libacl.so.1 linked) | Exception required (reachable) |
| 22-30 | CVE-2026-76642 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, mount, util-linux | 1:2.41.5-0+deb13u1 / 2.41.5-0+deb13u1 | bookworm/forky/sid | Unknown | Exception required |
| 31-39 | CVE-2026-78408 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, mount, util-linux | 1:2.41.5-0+deb13u1 / 2.41.5-0+deb13u1 | bookworm/forky/sid | Unknown | Exception required |
| 40-48 | CVE-2026-78409 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, mount, util-linux | 1:2.41.5-0+deb13u1 / 2.41.5-0+deb13u1 | bookworm/forky/sid | Unknown | Exception required |
| 49-57 | CVE-2026-78410 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, mount, util-linux | 1:2.41.5-0+deb13u1 / 2.41.5-0+deb13u1 | bookworm/forky/sid | Unknown | Exception required |
| 58-60 | CVE-2026-88806 | libx11-6, libx11-data, libx11-xcb1 | 2:1.8.12-1 | forky/sid | Unknown | Exception required |

**Total: 56 findings, all require exception coverage.**

---

## Compensating Controls (already in place)

From `docs/reviews/evidence/2026-12-02-remediation/controls-probe.out`:
- Container runs as uid 10001 (non-root)
- CapEff = 0 (no capabilities)
- NoNewPrivs = 1
- Seccomp enabled (mode 2)
- Root filesystem read-only
- /tmp mounted noexec
- /usr/bin, /etc not writable
- mount(2) returns EPERM
- Outbound network blocked

These controls significantly reduce exploitability but do NOT eliminate the need for exception coverage — the gate requires it regardless.

---

## Expiration and Reassessment

Each exception must include:
- `expires`: future date (recommended 30 days)
- Reassessment trigger: trixie-security point release publishing fixes for the affected packages
- When fixes land in trixie, the image must be rebuilt and exceptions re-evaluated

---

## Signing Instructions (owner only)

Do NOT execute `author_exception_record.py sign`. The owner must:

1. Review this package
2. Decide which findings to accept (all 56 require coverage for the gate to pass)
3. Create a draft record with `scripts/author_exception_record.py draft` covering ALL 56 findings
4. Sign with `scripts/author_exception_record.py sign` using `EXCEPTION_SIGNING_KEY`
5. The signed `active:` record is consumed by `scripts/validate_security_exceptions.py` in CI

Until signed and active, `security-exceptions.yaml` contains only `proposed:` (ignored by the gate) and the narration HIGH/CRITICAL gate remains fail-closed, blocking PR #80 and all dependent PRs.

---

## Smallest defensible set requiring formal risk acceptance

**All 56 findings.** No finding can be excluded without either a fix published in trixie-security or active exception coverage. Three exceptions are NOT sufficient — 53 findings would remain blocking.
