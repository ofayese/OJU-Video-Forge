# Per-Finding Decision Matrix — Narration Image HIGH Vulnerability Exceptions

**Source of truth:** `docs/reviews/evidence/2026-12-02-remediation/remed.trivy.json`
**Image:** `sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48`
**OCI Revision:** `15cc2b7`
**OS:** Debian 13 (trixie)
**Scanner:** Trivy 0.76.2
**Total HIGH findings:** 56
**Total CRITICAL findings:** 0
**Unique CVEs:** 19
**Fixed versions in trivy DB:** 0 (all `fixed=None`)
**Gate:** `scripts/validate_security_exceptions.py` (fail-closed)

---

## Discrepancies in pre-existing evidence

The following pre-existing files reference a *different* image baseline and must
be treated as stale — they do not match the actual trivy scan:

| File                                                 | Image                        | Revision               | Findings         | Status                              |
| ---------------------------------------------------- | ---------------------------- | ---------------------- | ---------------- | ----------------------------------- |
| `remed.trivy.json` (actual scan)                     | `sha256:9a5e2c61...48`       | `15cc2b7`              | 56               | **Authoritative**                   |
| `security-exceptions.yaml` (`proposed:` block)       | `sha256:9a5e2c61...48`       | `15cc2b7`              | 56               | Matches actual scan                 |
| `security-exception-inventory-verified.json`         | `sha256:8e082263...9a`       | `584672ba...d68`       | 61               | **Stale - different image**         |
| `ci_equivalent_exception_demo.py`                    | `sha256:8e082263...9a`       | `584672ba...d68`       | 61               | **Stale - different image**         |

The 61-finding baseline includes 5 `login` package findings (CVE-2026-76642,
78408, 78409, 78410 across `login`) plus CVE-2025-69720 on `ncurses-bin` that
are absent from the actual trivy scan. The 56-finding baseline in
`remed.trivy.json` and `security-exceptions.yaml` is the one the gate must be
satisfied against.

The demo script `ci_equivalent_exception_demo.py` also references
`validate_v3.py`, which does not exist. The actual gate is
`scripts/validate_security_exceptions.py`.

The trivy scan carries **0 RootFS layer DiffIDs** (`ImageConfig.RootFS` is
absent). The gate requires `--layers` to bind image content identity; CI
supplies this from the identity step which extracts layers from the scan.

---

## Finding disposition — all 56 findings require exception coverage

No CVE has a fixed version in the trivy DB for this image. Every finding must
be covered by an active exception (exact CVE + package + installed_version) or
remediated. There is no partial-coverage path: the gate requires 100% coverage.

### Group A — Util-linux family (32 findings, 4 CVEs)

All util-linux source packages: `trixie <no-dsa>` or deferred; fix in `sid`.
None are on the media/render path; container runs non-root (uid 10001), no
CAP_SYS_ADMIN, read-only rootfs, /tmp noexec, mount(2) returns EPERM.

| #         | CVE                  | Component           | Installed                | Fix status           | Reachable         | Residual risk         |
| --------- | -------------------- | ------------------- | ------------------------ | -------------------- | ----------------- | --------------------- |
| 1         | CVE-2026-76642       | bsdutils            | 1:2.41.5-0+deb13u1       | deferred (sid)       | No                | Low                   |
| 2         | CVE-2026-76642       | libblkid1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 3         | CVE-2026-76642       | liblastlog2-2       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 4         | CVE-2026-76642       | libmount1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 5         | CVE-2026-76642       | libsmartcols1       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 6         | CVE-2026-76642       | libuuid1            | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 7         | CVE-2026-76642       | mount               | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 8         | CVE-2026-76642       | util-linux          | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 9         | CVE-2026-78408       | bsdutils            | 1:2.41.5-0+deb13u1       | deferred (sid)       | No                | Low                   |
| 10        | CVE-2026-78408       | libblkid1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 11        | CVE-2026-78408       | liblastlog2-2       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 12        | CVE-2026-78408       | libmount1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 13        | CVE-2026-78408       | libsmartcols1       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 14        | CVE-2026-78408       | libuuid1            | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 15        | CVE-2026-78408       | mount               | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 16        | CVE-2026-78408       | util-linux          | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 17        | CVE-2026-78409       | bsdutils            | 1:2.41.5-0+deb13u1       | deferred (sid)       | No                | Low                   |
| 18        | CVE-2026-78409       | libblkid1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 19        | CVE-2026-78409       | liblastlog2-2       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 20        | CVE-2026-78409       | libmount1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 21        | CVE-2026-78409       | libsmartcols1       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 22        | CVE-2026-78409       | libuuid1            | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 23        | CVE-2026-78409       | mount               | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 24        | CVE-2026-78409       | util-linux          | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 25        | CVE-2026-78410       | bsdutils            | 1:2.41.5-0+deb13u1       | deferred (sid)       | No                | Low                   |
| 26        | CVE-2026-78410       | libblkid1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 27        | CVE-2026-78410       | liblastlog2-2       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 28        | CVE-2026-78410       | libmount1           | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 29        | CVE-2026-78410       | libsmartcols1       | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 30        | CVE-2026-78410       | libuuid1            | 2.41.5-0+deb13u1         | Deferred (sid)       | No                | Low                   |
| 31        | CVE-2026-78410       | mount               | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |
| 32        | CVE-2026-78410       | util-linux          | 2.41.5-0+deb13u1         | deferred (sid)       | No                | Low                   |

### Group B — OpenSSL family (6 findings, 2 CVEs)

`trixie <postponed>`; upstream 3.5 commit exists but not in trixie-security.
QUIC/TLS not used; internal endpoints are plain http on internal networks.
Linked by Python `_ssl` but not reached on the render path.

| #         | CVE                   | Component                     | Installed             | Fix status         | Reachable         | Residual risk         |
| --------- | --------------------- | ----------------------------- | --------------------- | ------------------ | ----------------- | --------------------- |
| 33        | CVE-2026-107494       | libssl3t64                    | 3.5.9-1~deb13u1       | postponed          | No                | Low                   |
| 34        | CVE-2026-107494       | openssl                       | 3.5.9-1~deb13u1       | postponed          | No                | Low                   |
| 35        | CVE-2026-107494       | openssl-provider-legacy       | 3.5.9-1~deb13u1       | postponed          | No                | Low                   |
| 36        | CVE-2026-124709       | libssl3t64                    | 3.5.9-1~deb13u1       | postponed          | No                | Low                   |
| 37        | CVE-2026-124709       | openssl                       | 3.5.9-1~deb13u1       | postponed          | No                | Low                   |
| 38        | CVE-2026-124709       | openssl-provider-legacy       | 3.5.9-1~deb13u1       | postponed          | No                | Low                   |

### Group C — Expat family (5 findings, 4 CVEs + 1 unfixed)

`trixie <no-dsa>`; fixed in `sid` for 4 CVEs. CVE-2026-137992 has no fix in
any Debian suite. `libexpat.so.1` is a dependency of ffmpeg/ffprobe via
libfontconfig; initialised for drawtext but only parses root-owned read-only
`/etc/fonts/fonts.conf`. No attacker-controlled XML crosses the boundary.

| #         | CVE                   | Component         | Installed             | Fix status           | Reachable                   | Residual risk         |
| --------- | --------------------- | ----------------- | --------------------- | -------------------- | --------------------------- | --------------------- |
| 39        | CVE-2026-113351       | libexpat1         | 2.9.0-1~deb13u1       | deferred (sid)       | Yes (fonts.conf only)       | Low-conditioned       |
| 40        | CVE-2026-115506       | libexpat1         | 2.9.0-1~deb13u1       | deferred (sid)       | Yes (fonts.conf only)       | Low-conditioned       |
| 41        | CVE-2026-117610       | libexpat1         | 2.9.0-1~deb13u1       | deferred (sid)       | Yes (fonts.conf only)       | Low-conditioned       |
| 42        | CVE-2026-118370       | libexpat1         | 2.9.0-1~deb13u1       | deferred (sid)       | Yes (fonts.conf only)       | Low-conditioned       |
| 43        | CVE-2026-137992       | libexpat1         | 2.9.0-1~deb13u1       | NONE (unfixed)       | Yes (fonts.conf only)       | Low-conditioned       |

### Group D — SQLite3 family (3 findings, 3 CVEs)

`trixie flagged; fix in newer source`. Python `sqlite3` stdlib imported in
`api.py:8` solely for `SQLITE_CONSTRAINT_UNIQUE` at `api.py:545`. Worker uses
PostgreSQL. No FTS5, no session changeset, no SQLite database opened on render
path.

| #         | CVE                   | Component          | Installed              | Fix status         | Reachable         | Residual risk         |
| --------- | --------------------- | ------------------ | ---------------------- | ------------------ | ----------------- | --------------------- |
| 44        | CVE-2026-119373       | libsqlite3-0       | 3.46.1-7+deb13u2       | deferred           | No                | Low                   |
| 45        | CVE-2026-119374       | libsqlite3-0       | 3.46.1-7+deb13u2       | deferred           | No                | Low                   |
| 46        | CVE-2026-119379       | libsqlite3-0       | 3.46.1-7+deb13u2       | deferred           | No                | Low                   |

### Group E — Systemd family (2 findings, 1 CVE)

`trixie <no-dsa>`; fixed in `sid`. systemd not PID 1, udev not running.

| #         | CVE                  | Component         | Installed              | Fix status           | Reachable         | Residual risk         |
| --------- | -------------------- | ----------------- | ---------------------- | -------------------- | ----------------- | --------------------- |
| 47        | CVE-2026-16742       | libsystemd0       | 257.13-1~deb13u1       | deferred (sid)       | No                | Low                   |
| 48        | CVE-2026-16742       | libudev1          | 257.13-1~deb13u1       | deferred (sid)       | No                | Low                   |

### Group F — NCurses family (3 findings, 1 CVE)

`trixie <no-dsa>`; fixed in `sid`. No terminal UI, terminfo data only.

| #         | CVE                  | Component          | Installed            | Fix status           | Reachable         | Residual risk         |
| --------- | -------------------- | ------------------ | -------------------- | -------------------- | ----------------- | --------------------- |
| 49        | CVE-2025-69720       | libncursesw6       | 6.5+20250216-2       | deferred (sid)       | No                | Low                   |
| 50        | CVE-2025-69720       | libtinfo6          | 6.5+20250216-2       | deferred (sid)       | No                | Low                   |
| 51        | CVE-2025-69720       | ncurses-base       | 6.5+20250216-2       | deferred (sid)       | No                | Low                   |

### Group G — Libsndfile (1 finding, 1 CVE — genuinely unfixed)

CVE-2026-37555 is genuinely unfixed upstream (`unavailable` in trixie and sid).
`soundfile.write` only; `soundfile 0.14.0` loads its own bundled
`libsndfile_x86_64.so` rather than the system package. System `libsndfile1`
is linked but not the library actually loaded by the narration path.

| #         | CVE                  | Component         | Installed             | Fix status           | Reachable                 | Residual risk         |
| --------- | -------------------- | ----------------- | --------------------- | -------------------- | ------------------------- | --------------------- |
| 52        | CVE-2026-37555       | libsndfile1       | 1.2.2-2+deb13u1       | NONE (unfixed)       | Bundled, not system       | Low-conditioned       |

### Group H — Libacl (1 finding, 1 CVE — reachable linked library)

`trixie <no-dsa>`; fixed in `sid`. POSIX ACLs not used by the render path.
`libacl.so.1` linked but `not-exercised` on the media path.

| #         | CVE                  | Component         | Installed         | Fix status           | Reachable                   | Residual risk         |
| --------- | -------------------- | ----------------- | ----------------- | -------------------- | --------------------------- | --------------------- |
| 53        | CVE-2026-54369       | libacl1           | 2.3.2-2+b1        | deferred (sid)       | Linked, not exercised       | Low                   |

### Group I — LibX11 (3 findings, 1 CVE)

`trixie <no-dsa>`; fixed in `sid`. Headless; no X server or client. Not loaded.

| #         | CVE                  | Component         | Installed         | Fix status           | Reachable         | Residual risk         |
| --------- | -------------------- | ----------------- | ----------------- | -------------------- | ----------------- | --------------------- |
| 54        | CVE-2026-88806       | libx11-6          | 2:1.8.12-1        | deferred (sid)       | No                | Low                   |
| 55        | CVE-2026-88806       | libx11-data       | 2:1.8.12-1        | deferred (sid)       | No                | Low                   |
| 56        | CVE-2026-88806       | libx11-xcb1       | 2:1.8.12-1        | deferred (sid)       | No                | Low                   |

---

## Remediation status summary

| Group                | Findings         | CVEs         | Fix available in trixie        | Action                          |
| -------------------- | ---------------- | ------------ | ------------------------------ | ------------------------------- |
| A (util-linux)       | 32               | 4            | No (deferred/sid)              | Exception                       |
| B (openssl)          | 6                | 2            | No (postponed)                 | Exception                       |
| C (expat)            | 5                | 5            | 4 deferred, 1 none             | Exception                       |
| D (sqlite3)          | 3                | 3            | No                             | Exception                       |
| E (systemd)          | 2                | 1            | No (deferred/sid)              | Exception                       |
| F (ncurses)          | 3                | 1            | No (deferred/sid)              | Exception                       |
| G (libsndfile)       | 1                | 1            | NONE (unfixed)                 | Exception                       |
| H (libacl)           | 1                | 1            | No (deferred/sid)              | Exception                       |
| I (libx11)           | 3                | 1            | No (deferred/sid)              | Exception                       |
| **Total**            | **56**           | **19**       | **0**                          | **All require exception**       |

---

## Perl-base historical finding (separate)

CVE-2026-9538 on `perl-base` 5.40.1-6+deb13u1 appears in
`security-exception-inventory-verified.json` (61-finding baseline) but is
**absent from the actual trivy scan** (`remed.trivy.json`, 56 findings).
Kept separate as a historical record; not part of the 56.

---

## Compensating controls (already in place, from `controls-probe.out`)

- Container runs as uid 10001 (non-root)
- CapEff = 0 (no capabilities)
- NoNewPrivs = 1
- Seccomp enabled (mode 2)
- Root filesystem read-only
- /tmp mounted noexec
- /usr/bin, /etc not writable
- mount(2) returns EPERM
- Outbound network blocked

These reduce exploitability but do NOT eliminate the gate requirement for
exception coverage. The gate requires 100% coverage regardless of controls.

---

## Exception parameters (for owner decision)

- **Maximum proposed duration:** 30 days per finding
- **Reassessment trigger:** trixie-security point release publishing fixes for affected packages
- **When fixes land:** image must be rebuilt, exceptions re-evaluated and re-signed
- **Binding:** exact CVE + package + installed_version + image digest + OCI revision + layer digests
- **Revocation:** replay-protected via `revoked:` registry; expired or revoked records fail closed

---

## Owner decision required

All 56 findings require formal risk acceptance via active exception coverage.
No finding can be excluded without either a fix published in trixie-security
or active exception coverage. The gate blocks until all 56 are covered by a
single owner-signed `active:` record.
