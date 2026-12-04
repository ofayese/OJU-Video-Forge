# Owner Decision Package — Narration Image HIGH Vulnerability Exceptions

**Generated:** 2026-12-04T23:45:00Z
**Image:** sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48
**OCI Revision:** 15cc2b7
**OS:** Debian 13.8 (trixie)
**Trivy:** 0.76.2, DB mirror.gcr.io/aquasec/trivy-db:2
**Total findings:** 56 HIGH, 0 CRITICAL
**Source:** docs/reviews/evidence/2026-12-02-remediation/

---

## Executive Summary

All 56 HIGH findings are in Debian 13 (trixie) base OS packages. Zero fixed versions are available in trixie (`fixed_versions_present: 0`). All packages are already at the latest archive candidate. No package upgrade can remediate these findings.

Two remediation paths exist:
1. **Wait for Debian trixie-security updates** (fixes exist in forky/sid for most CVEs)
2. **Owner-approved exceptions** for findings that cannot be remediated yet

The `security-exceptions.yaml` file explicitly warns: "WARNING - this proposal does NOT satisfy the 'no available fix' precondition for most of its findings." Only findings with genuinely no fix upstream should receive exceptions. The rest should await trixie-security point releases.

---

## Category 1: Genuinely Unfixed — Requires Owner Exception (2 findings)

These CVEs have no published fix in any Debian suite (bookworm, forky, sid, or trixie all show `open`). Formal risk acceptance is the only option.

| # | CVE | Component | Installed | Reachable | Evidence |
|---|-----|-----------|-----------|-----------|----------|
| 1 | CVE-2026-137992 | libexpat1 | 2.9.0-1~deb13u1 | Unknown | suite-fix.out: all suites open, fixed_in: none |
| 2 | CVE-2026-37555 | libsndfile1 | 1.2.2-2+deb13u1 | Unknown | suite-fix.out: all suites open, fixed_in: none |

**Owner decision required:** Sign exceptions for these 2 findings. Maximum validity: 30 days. Reassessment trigger: new Debian security advisory (DSA) for trixie.

---

## Category 2: Reachable — Requires Owner Exception (1 finding)

This CVE has a fix in forky/sid but not trixie. The vulnerability is reachable in the running container, increasing risk.

| # | CVE | Component | Installed | Reachable | Evidence |
|---|-----|-----------|-----------|-----------|----------|
| 3 | CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | YES | controls-probe.out: `libacl.so.1 => /lib/x86_64-linux-gnu/libacl.so.1` (linked by running process) |

**Owner decision required:** Sign exception for this finding. Fix available in forky/sid (2.4.0-1) but not trixie. Maximum validity: 30 days. Reassessment trigger: trixie-security update for libacl1.

---

## Category 3: Fix Exists in Forky/Sid/Bookworm — Do NOT Exception (53 findings)

These CVEs have published fixes in forky (testing), sid (unstable), and/or bookworm (oldstable), but not yet in trixie-security. The correct remediation is to **wait for the Debian trixie-security point release**, not to grant exceptions. Granting exceptions here would violate the `security-exceptions.yaml` warning that most findings do NOT satisfy the "no available fix" precondition.

| CVE | Component(s) | Fix in | Trixie Status | Findings Count |
|-----|-------------|--------|---------------|----------------|
| CVE-2025-69720 | libncursesw6, libtinfo6, ncurses-base | forky, sid (6.6+20251231-1) | open | 3 |
| CVE-2026-107494 | libssl3t64, openssl, openssl-provider-legacy | bookworm, sid | open | 3 |
| CVE-2026-113351 | libexpat1 | forky, sid (2.10.0-1) | open | 1 |
| CVE-2026-115506 | libexpat1 | forky, sid (2.10.0-1) | open | 1 |
| CVE-2026-117610 | libexpat1 | forky, sid (2.10.0-1) | open | 1 |
| CVE-2026-118370 | libexpat1 | forky, sid (2.10.0-1) | open | 1 |
| CVE-2026-119373 | libsqlite3-0 | forky, sid (3.54.1-1) | open | 1 |
| CVE-2026-119374 | libsqlite3-0 | forky, sid (3.54.1-1) | open | 1 |
| CVE-2026-119379 | libsqlite3-0 | forky, sid (3.54.1-1) | open | 1 |
| CVE-2026-124709 | libssl3t64, openssl, openssl-provider-legacy | bookworm, sid | open | 3 |
| CVE-2026-16742 | libsystemd0, libudev1 | forky, sid (261.2-1) | open | 2 |
| CVE-2026-76642 | util-linux family (9 pkgs) | bookworm, forky, sid | open | 9 |
| CVE-2026-78408 | util-linux family (9 pkgs) | bookworm, forky, sid | open | 9 |
| CVE-2026-78409 | util-linux family (9 pkgs) | bookworm, forky, sid | open | 9 |
| CVE-2026-78410 | util-linux family (9 pkgs) | bookworm, forky, sid | open | 9 |
| CVE-2026-88806 | libx11-6, libx11-data, libx11-xcb1 | forky, sid (2:1.8.14-1) | open | 3 |

**Total Category 3: 53 findings**

**Remediation:** Monitor Debian trixie-security. When point releases publish, rebuild the narration image and the findings clear automatically. Do NOT grant exceptions.

---

## Compensating Controls (already in place)

From controls-probe.out:
- Container runs as uid 10001 (non-root)
- CapEff = 0 (no capabilities)
- NoNewPrivs = 1
- Seccomp enabled
- Root filesystem read-only
- /tmp mounted noexec
- /usr/bin, /etc not writable
- mount(2) returns EPERM
- Outbound network blocked

These controls significantly reduce exploitability of all 56 findings.

---

## Recommended Owner Decision

**APPROVE exceptions for Category 1 + 2 (3 findings total):**
- CVE-2026-137992 | libexpat1
- CVE-2026-37555 | libsndfile1
- CVE-2026-54369 | libacl1 (reachable)

**DEFER Category 3 (53 findings):** Await trixie-security updates. Do not grant exceptions.

**Smallest defensible set requiring formal risk acceptance: 3 findings.**

---

## Signing Instructions (owner only)

Do NOT execute `author_exception_record.py sign`. The owner must:
1. Review this package
2. Decide which findings to accept
3. Run `scripts/author_exception_record.py sign` with the EXCEPTION_SIGNING_KEY
4. The signed `active:` record is then consumed by `scripts/validate_security_exceptions.py` in CI

Until signed, `security-exceptions.yaml` contains only `proposed:` (ignored by the gate) and the narration HIGH/CRITICAL gate remains fail-closed.
