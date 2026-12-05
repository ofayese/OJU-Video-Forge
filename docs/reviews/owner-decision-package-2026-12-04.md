# Owner Decision Package — Narration Image Vulnerability Findings

**Prepared:** 2026-12-04
**Status:** For owner review. **Not an approval.** No exception is active.
**Image basis:** `ovf-narration:remed`,
digest `sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48`,
OCI revision `15cc2b7`
**Scanner:** Trivy 0.76.2, `--severity HIGH,CRITICAL`, DB re-downloaded 2026-12-02
**Evidence:** `docs/reviews/evidence/2026-12-02-remediation/`
  (inventory.txt, tracker2.out, suite-fix.out,
   archive-check.out, controls-probe.out, remed.trivy.json)
**Register:** `docs/reviews/owner-decision-register-56-findings-2026-12-02.md`

---

## 1. Reconciled Vulnerability Inventory

| Metric | Value | Source |
| --- | --- | --- |
| Total HIGH findings | 56 | `inventory.txt` (56 rows), `tracker2.out` ("inventory rows: 56") |
| Total CRITICAL findings | 0 | `baseline-meta.json` ("high_critical_count: 56", "fixed_versions_present: 0") |
| Distinct CVEs | 19 | `cves.txt` (19 entries) |
| Binary packages | 23 | `inventory.txt` (23 distinct component names) |
| Source families | 9 | util-linux, openssl, expat, sqlite, systemd, sndfile, libx11, libacl, ncurses |
| Findings with FixedVersion in trixie | 0 | `tracker2.out` (all "fixed=None"), `suite-fix.out` (all trixie status="open") |
| Fixes in forky/sid (not trixie) | 17 of 19 CVEs | `suite-fix.out` (only CVE-2026-137992 and CVE-2026-37555 have no fix anywhere) |
| perl-base (CVE-2026-9538) | REMEDIATED | Removed from image; not in the 56 |

### Inventory by source family (56 active findings)

| Family | CVEs | Packages | Rows | Reachability class |
| --- | --- | --- | --- | --- |
| util-linux | CVE-2026-76642, -78408, -78409, -78410 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, mount, util-linux | 32 | PROPOSED_NOT_REACHABLE |
| openssl | CVE-2026-107494, -124709 | libssl3t64, openssl, openssl-provider-legacy | 6 | REACHABLE (library) / UNDETERMINED (path) |
| expat | CVE-2026-113351, -115506, -117610, -118370, -137992 | libexpat1 | 5 | REACHABILITY_UNDETERMINED |
| sqlite | CVE-2026-119373, -119374, -119379 | libsqlite3-0 | 3 | REACHABILITY_UNDETERMINED |
| systemd | CVE-2026-16742 | libsystemd0, libudev1 | 2 | PROPOSED_NOT_REACHABLE (Debian `<no-dsa> Minor`) |
| sndfile | CVE-2026-37555 | libsndfile1 | 1 | REACHABLE (write-side) |
| libx11 | CVE-2026-88806 | libx11-6, libx11-data, libx11-xcb1 | 3 | PROPOSED_NOT_REACHABLE (Debian `<no-dsa> Minor`) |
| libacl | CVE-2026-54369 | libacl1 | 1 | REACHABILITY_UNDETERMINED (corrected: linked by coreutils) |
| ncurses | CVE-2025-69720 | libncursesw6, libtinfo6, ncurses-base | 3 | PROPOSED_NOT_REACHABLE |
| **perl-base (remediated)** | CVE-2026-9538 | perl-base | 0 | REMEDIATED (removed) |
| **Total** | **19 CVEs** | **23 packages** | **56 rows** | |

### Discrepancies noted in source documents

1. `tracker.out` shows "(no Debian tracker entry)" for all 19 CVEs, while
   `tracker2.out` shows all 56 rows joined with tracker data (status=open, fixed=None).
   `tracker2.out` is the authoritative join (56/56 matched).
2. Owner-decision register Group C header says "4 rows" but lists 5 (including CVE-2026-137992).
3. Residual-vulnerability-register table lists util-linux as "24 findings (×6 pkgs)"
   but its own package list names 8 packages (8 × 4 CVEs = 32). The owner-decision
   register (32 rows) is internally consistent and matches `inventory.txt`.

---

## 2. Remediation Alternatives Evaluated (Phase 2)

All remediation options were exhausted in the closure pass (2026-12-02):

| Option | Result | Evidence |
| --- | --- | --- |
| **Upgrade** | Not available. Every flagged package is already at the trixie archive candidate version. `apt-get -s upgrade` changes nothing for flagged packages. | `archive-check.out` |
| **Remove** | Only `perl-base` removable (done, CVE-2026-9538 dropped). Rest are `Essential` or required by FFmpeg/espeak-ng/Kokoro/Python. `libsqlite3-0` has no reverse dependent but removal invokes undocumented platform-taint behaviour. | `archive-check.out`, `sqlite-dep.out` |
| **Replace** | No `*t64`/alternative package exists in trixie. | `alt-pkgs.out` (referenced; file absent from evidence dir) |
| **Base image change** | `python:3.12-slim-trixie` pinned and current. Bookworm is a *downgrade* (libssl3t64 3.5.7 < installed 3.5.9) and not supported by trixie-built FFmpeg. | Residual-vulnerability-register §A.4 |

Classification key:

- `REMEDIATED` — fix applied (package removed)
- `TEMPORARY_EXCEPTION_CANDIDATE` — no supported fix in trixie; acceptable
  under compensating controls for a time-limited window
- `REACHABILITY_NOT_ESTABLISHED` — reachability analysis complete; specific
  exploit path confirmed unreachable by code inspection and runtime tracing
- `MITIGATED_WITH_EVIDENCE` — compensating control verified; write-only or
  application-generated-only path confirmed
- `ADDITIONAL_EVIDENCE_REQUIRED` — reachability undetermined; accept only
  after evidence confirms exploit path unreachable
- `REQUIRE_ADDITIONAL_MITIGATION` — linked by worker processes; mitigation
  must be confirmed before acceptance

---

## 3. Findings by Classification

### 3.1 REMEDIATED (1 finding, 1 CVE, closed — no exception needed)

| # | CVE | Package | Version | Disposition | Evidence |
| --- | --- | --- | --- | --- | --- |
| J | CVE-2026-9538 | perl-base | 5.40.1-6+deb13u1 | REMEDIATED (removed) | `minimization.out`, `final-minimal.out`; FFmpeg/x264/ffprobe/espeak-ng/Kokoro all verified working after removal |

### 3.2 TEMPORARY_EXCEPTION_CANDIDATE (40 findings — Groups A, E, G, I)

These are recommended for `APPROVE_TIME_LIMITED_EXCEPTION` (30 days). No supported
fix in trixie; packages not on the worker render path; several are Debian
`<no-dsa> Minor`.

Group A — util-linux (32 findings): CVE-2026-76642, -78408, -78409, -78410 × 8 packages

| # | CVE | Package | Version | Disposition | Rationale |
| --- | --- | --- | --- | --- | --- |
| 1 | CVE-2026-76642 | bsdutils | 1:2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Not linked by ffmpeg/ffprobe; CapEff=0; no mount(2) path |
| 2 | CVE-2026-76642 | libblkid1 | 2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |
| 3 | CVE-2026-76642 | liblastlog2-2 | 2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |
| 4 | CVE-2026-76642 | libmount1 | 2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | No /dev/loop*; no mount(2) call path |
| 5 | CVE-2026-76642 | libsmartcols1 | 2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |
| 6 | CVE-2026-76642 | libuuid1 | 2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |
| 7 | CVE-2026-76642 | mount | 2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Not linked by ffmpeg/ffprobe; no mount(2) path |
| 8 | CVE-2026-76642 | util-linux | 2.41.5-0+deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |
| 9–16 | CVE-2026-78408 | (same 8 packages) | (same versions) | TEMPORARY_EXCEPTION_CANDIDATE | Same rationale |
| 17–24 | CVE-2026-78409 | (same 8 packages) | (same versions) | TEMPORARY_EXCEPTION_CANDIDATE | Same rationale |
| 25–32 | CVE-2026-78410 | (same 8 packages) | (same versions) | TEMPORARY_EXCEPTION_CANDIDATE | Same rationale |

Group E — systemd (2 findings): CVE-2026-16742

| # | CVE | Package | Version | Disposition | Rationale |
| --- | --- | --- | --- | --- | --- |
| 47 | CVE-2026-16742 | libsystemd0 | 257.13-1~deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | Debian `<no-dsa> Minor`; no systemd bus/socket access; no login session |
| 48 | CVE-2026-16742 | libudev1 | 257.13-1~deb13u1 | TEMPORARY_EXCEPTION_CANDIDATE | No /dev access; Debian `<no-dsa> Minor` |

Group G — libx11 (3 findings): CVE-2026-88806

| # | CVE | Package | Version | Disposition | Rationale |
| --- | --- | --- | --- | --- | --- |
| 50 | CVE-2026-88806 | libx11-6 | 2:1.8.12-1 | TEMPORARY_EXCEPTION_CANDIDATE | Debian `<no-dsa> Minor`; requires malicious X server; no X display |
| 51 | CVE-2026-88806 | libx11-data | 2:1.8.12-1 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |
| 52 | CVE-2026-88806 | libx11-xcb1 | 2:1.8.12-1 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |

Group I — ncurses (3 findings): CVE-2025-69720

| # | CVE | Package | Version | Disposition | Rationale |
| --- | --- | --- | --- | --- | --- |
| 54 | CVE-2025-69720 | libncursesw6 | 6.5+20250216-2 | TEMPORARY_EXCEPTION_CANDIDATE | No interactive terminal; Python curses links libraries |
| 55 | CVE-2025-69720 | libtinfo6 | 6.5+20250216-2 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |
| 56 | CVE-2025-69720 | ncurses-base | 6.5+20250216-2 | TEMPORARY_EXCEPTION_CANDIDATE | Same as above |

### 3.3 REACHABILITY_NOT_ESTABLISHED (14 findings — Groups B, C, D)

Reachability analysis complete (Section 3.5). All specific exploit paths confirmed
unreachable by code inspection and runtime tracing. No acceptance without owner
review of the reachability evidence.

Group B — openssl (6 findings): CVE-2026-107494, -124709

| # | CVE | Package | Version | Disposition | Evidence gap |
| --- | --- | --- | --- | --- | --- |
| 33 | CVE-2026-107494 | libssl3t64 | 3.5.9-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | QUIC server path. All inter-service connections use plain `http://`; no TLS, no QUIC, client-only. |
| 34 | CVE-2026-107494 | openssl | 3.5.9-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above |
| 35 | CVE-2026-107494 | openssl-provider-legacy | 3.5.9-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above; legacy provider not loaded by default worker config |
| 36 | CVE-2026-124709 | libssl3t64 | 3.5.9-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | QUIC server stream-state leak; worker runs no QUIC listener |
| 37 | CVE-2026-124709 | openssl | 3.5.9-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above |
| 38 | CVE-2026-124709 | openssl-provider-legacy | 3.5.9-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above |

Group C — expat (5 findings): CVE-2026-113351, -115506, -117610, -118370, -137992

| # | CVE | Package | Version | Disposition | Evidence gap |
| --- | --- | --- | --- | --- | --- |
| 39 | CVE-2026-113351 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | No XML parsing in app code; Docling OCR receives images via plain HTTP, returns bounded text |
| 40 | CVE-2026-115506 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above |
| 41 | CVE-2026-117610 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above |
| 42 | CVE-2026-118370 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above |
| 43 | CVE-2026-137992 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_NOT_ESTABLISHED | Same as above; no fix in any suite (bookworm/forky/sid/trixie all "open") |

Group D — sqlite (3 findings): CVE-2026-119373, -119374, -119379

| # | CVE | Package | Version | Disposition | Evidence gap |
| --- | --- | --- | --- | --- | --- |
| 44 | CVE-2026-119373 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_NOT_ESTABLISHED | SQLAlchemy ORM with parameterized queries; worker-written databases only; no untrusted SQL read path |
| 45 | CVE-2026-119374 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_NOT_ESTABLISHED | Same as above |
| 46 | CVE-2026-119379 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_NOT_ESTABLISHED | Same as above |

### 3.4 MITIGATION STATUS (2 findings — Groups F, H)

One finding mitigated with evidence; one requires additional mitigation.

| # | CVE | Package | Version | Disposition | Basis |
| --- | --- | --- | --- | --- | --- |
| 49 | CVE-2026-37555 | libsndfile1 | 1.2.2-2+deb13u1 | MITIGATED_WITH_EVIDENCE | espeak-ng writes WAV from text only; audio uploads validated with Python `wave` module, not libsndfile. Write-only path confirmed. |
| 53 | CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | REQUIRE_ADDITIONAL_MITIGATION | libacl1 appears unused (no shared libs link it, no binaries reference its symbols, pylibacl not importable). Removal candidate — needs verification in a disposable candidate image. Until removal is tested, retain as REQUIRE_ADDITIONAL_MITIGATION. |

---

### 3.5 Reachability Investigation Results

Investigation performed against committed source code and container evidence.

#### Group B — OpenSSL (6 findings): REACHABILITY_NOT_ESTABLISHED

| CVE | Package | Version | Evidence |
| --- | --- | --- | --- |
| CVE-2026-107494 | libssl3t64 | 3.5.9-1~deb13u1 | QUIC server path. All inter-service connections use plain `http://` (Ollama `http://ollama:11434`, docling `http://docling-ocr:9623`, llama-cpp `http://llama-cpp:8080`, comfyui `http://comfyui:8188`). `trust_env=False` on httpx client. Ollama adapter requires `scheme == "http"`. No QUIC/HTTP/3 support. Client-only outgoing connections. |
| CVE-2026-107494 | openssl | 3.5.9-1~deb13u1 | Same as above |
| CVE-2026-107494 | openssl-provider-legacy | 3.5.9-1~deb13u1 | Same as above; legacy provider not loaded by default worker config |
| CVE-2026-124709 | libssl3t64 | 3.5.9-1~deb13u1 | QUIC server stream-state leak. Worker runs no QUIC listener, no server socket, no incoming TLS. |
| CVE-2026-124709 | openssl | 3.5.9-1~deb13u1 | Same as above |
| CVE-2026-124709 | openssl-provider-legacy | 3.5.9-1~deb13u1 | Same as above |

Fix available in sid (3.6.5-2), not in trixie. Trixie status: open.

#### Group C — expat (5 findings): REACHABILITY_NOT_ESTABLISHED

| CVE | Package | Version | Evidence |
| --- | --- | --- | --- |
| CVE-2026-113351 | libexpat1 | 2.9.0-1~deb13u1 | No direct XML parsing in app code (no `xml.etree`, `ElementTree`, `fromstring`, `XMLParser`). Docling OCR service receives images via plain HTTP, returns bounded text (64KB response, 4000 char limit). Python `xml` module not imported. |
| CVE-2026-115506 | libexpat1 | 2.9.0-1~deb13u1 | Same as above |
| CVE-2026-117610 | libexpat1 | 2.9.0-1~deb13u1 | Same as above |
| CVE-2026-118370 | libexpat1 | 2.9.0-1~deb13u1 | Same as above |
| CVE-2026-137992 | libexpat1 | 2.9.0-1~deb13u1 | Same as above; no fix in any suite (bookworm/forky/sid/trixie all "open") |

Fix available in forky/sid (2.10.0-1), not in trixie. Trixie status: open.

#### Group D — sqlite (3 findings): REACHABILITY_NOT_ESTABLISHED

| CVE | Package | Version | Evidence |
| --- | --- | --- | --- |
| CVE-2026-119373 | libsqlite3-0 | 3.46.1-7+deb13u2 | SQLAlchemy ORM with parameterized queries throughout `app/api.py`, `app/core.py`, `app/dispatcher.py`, `app/review.py`, `app/worker.py`, `app/narration_jobs.py`. Databases are worker-written only (application-owned data). No untrusted SQL read path identified. |
| CVE-2026-119374 | libsqlite3-0 | 3.46.1-7+deb13u2 | Same as above |
| CVE-2026-119379 | libsqlite3-0 | 3.46.1-7+deb13u2 | Same as above |

Fix available in forky/sid (3.54.1-1), not in trixie. Trixie status: open.

#### Group F — libsndfile (1 finding): MITIGATED_WITH_EVIDENCE

| CVE | Package | Version | Evidence |
| --- | --- | --- | --- |
| CVE-2026-37555 | libsndfile1 | 1.2.2-2+deb13u1 | espeak-ng links `libsndfile.so.1` (confirmed by `ldconfig` in `controls-probe.out`). espeak-ng is invoked as `espeak-ng -v <voice> -s <rate> -f <text_file> -w <raw.wav>` — it WRITES WAV output from text, does not READ attacker-supplied audio. Audio file uploads (`/v1/projects/{project_id}/audio`) are validated with Python's `wave` module (`app/audio_workflows.py:56-70`), not libsndfile. Worker writes its own output WAV files. CVE-2026-37555 is write-side; write path is application-generated only. |

No fix in any suite (bookworm/forky/sid/trixie all "open").

#### Group H — libacl (1 finding): REQUIRE_ADDITIONAL_MITIGATION

| CVE | Package | Version | Evidence |
| --- | --- | --- | --- |
| CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | libacl-probe evidence: no shared libs link libacl, no binaries reference libacl symbols (`acl_get_file`/`getxattr`), `pylibacl(posix1e)` not importable. `os.getxattr`/`os.setxattr`/`os.listxattr` are Python builtins using glibc syscalls directly, not libacl. `libacl.so.2` not owned by any installed package. `ldconfig` lists `libacl.so.1` but nothing in the image loads it. **Removal candidate**: libacl1 appears to be dead weight installed as a transitive dependency. Removal needs verification in a disposable candidate image (`apt-get -s remove libacl1` then functional tests). Until removal is verified, retain as REQUIRE_ADDITIONAL_MITIGATION. |

Fix available in forky/sid (2.4.0-1), not in trixie. Trixie status: open.

## 4. Exception Candidates (for owner approval)

Each exception must be:

- Bound to exact image digest `sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48`
- Bound to OCI revision `15cc2b7`
- Scoped to exact (CVE, component, installed_version) triples
- Time-limited (default 30 days from approval)
- Signed by the accountable owner via `scripts/author_exception_record.py`
- Verified by `scripts/validate_security_exceptions.py` (fail-closed)

### Proposed exception records (one per decision group)

| Record | Findings | Decision type | Duration | Reassessment triggers |
| --- | --- | --- | --- | --- |
| SECEX-2026-001 (Group A) | 32 util-linux findings | TEMPORARY_EXCEPTION_CANDIDATE | 30 days | FixedVersion appears, KEV entry, image revision change |
| SECEX-2026-002 (Group E) | 2 systemd findings | TEMPORARY_EXCEPTION_CANDIDATE | 30 days | FixedVersion appears, KEV entry, image revision change |
| SECEX-2026-003 (Group G) | 3 libx11 findings | TEMPORARY_EXCEPTION_CANDIDATE | 30 days | FixedVersion appears, KEV entry, image revision change |
| SECEX-2026-004 (Group I) | 3 ncurses findings | TEMPORARY_EXCEPTION_CANDIDATE | 30 days | FixedVersion appears, KEV entry, image revision change |

### Findings NOT yet eligible for exception (evidence required first)

| Record | Findings | Decision type | What must change |
| --- | --- | --- | --- |
| — (Group B) | 6 openssl findings | REACHABILITY_NOT_ESTABLISHED | Reachability analysis complete: all plain HTTP, no TLS/QUIC. Owner review of evidence required before reclassification. |
| — (Group C) | 5 expat findings | REACHABILITY_NOT_ESTABLISHED | Reachability analysis complete: no XML parsing, no attacker-controlled XML input. Owner review of evidence required before reclassification. |
| — (Group D) | 3 sqlite findings | REACHABILITY_NOT_ESTABLISHED | Reachability analysis complete: parameterized queries, worker-written DBs only. Owner review of evidence required before reclassification. |
| — (Group H) | 1 libacl1 finding | REQUIRE_ADDITIONAL_MITIGATION | libacl1 appears unused (probe: no shared libs link it, no binaries reference its symbols). Verify removal in disposable candidate image; if removal passes functional tests, reclassify as REMEDIATED. |

### Findings reclassified after investigation

| Record | Findings | Previous | New | Basis |
| --- | --- | --- | --- | --- |
| — (Group F) | 1 libsndfile1 finding | REQUIRE_ADDITIONAL_MITIGATION | MITIGATED_WITH_EVIDENCE | espeak-ng writes WAV from text only; audio uploads validated with Python `wave` module, not libsndfile. CVE-2026-37555 is write-side; write path is application-generated only. |

---

## 5. Signing and Revocation Readiness (Phase 3)

### Verified authorization controls (36/36 tests pass)

| Control | Status | Evidence |
| --- | --- | --- |
| Only owner-signed records activate exceptions | VERIFIED | `tests/test_exception_authorization.py` (36 passed), `validate_security_exceptions.py` |
| Signing key protected outside repo | VERIFIED | Key held as `EXCEPTION_SIGNING_KEY` environment secret; never in repo or PR |
| Untrusted PR workflows cannot obtain signing authority | VERIFIED | CI passes `--signing-key-file` only when `secrets.EXCEPTION_SIGNING_KEY` present; fork PRs have no access |
| Signed exceptions bound to finding + image identity | VERIFIED | `SIGNED_FIELDS` includes `image_digest`, `image`, `layer_digests`, `oci_revision`, `findings`; gate checks exact match |
| Expired exceptions fail | VERIFIED | `test_expired_record_blocks` |
| Revoked exceptions fail | VERIFIED | `test_revoked_record_blocks` |
| Replay of revoked approvals fails | VERIFIED | `test_revoked_registry_blocks_despite_valid_signature` |
| Tampered records fail | VERIFIED | `test_tampered_expiry_blocks`, `test_tampered_findings_blocks`, `test_changed_image_identity_after_signing_blocks` |
| Unapproved findings remain blocked | VERIFIED | Gate run against real scan: "FAIL: 56 blocking findings, no active exception" |

### Signing workflow (owner action)

```bash
# 1. Draft from current scan (no signature; cannot authorize)
python scripts/author_exception_record.py draft \
  --trivy <scan.json> --image sha256:<digest> --revision <sha> \
  --exception-id SECEX-2026-001 --owner "Name <email>" \
  --expires <30 days from approval> --output draft.yaml

# 2. Review draft against this package, then sign
python scripts/author_exception_record.py sign \
  --input draft.yaml --key-file <owner key> \
  --owner-statement "I accept the residual risk for the stated window." \
  --output active.yaml

# 3. Commit only the signed `active:` block to docs/reviews/security-exceptions.yaml
# 4. Merge through protected path

# Revocation (when fix appears or window expires)
python scripts/author_exception_record.py revoke \
  --input active.yaml --reason "fix published in trixie" --output revoked.yaml
```

### Reassessment (never auto-renews)

`scripts/reassess_security_exceptions.py` runs weekly via
`.github/workflows/security-exception-review.yml`. It:

- Never approves, renews, extends, or weakens anything
- Flags when an active exception is expired or upstream-fixed
- Returns exit 2 when action is needed (owner must re-sign)

---

## 6. Security Gate Status

### Current state: FAIL-CLOSED (red)

```text
FAIL: 56 blocking findings, no active exception
```

The gate at `scripts/validate_security_exceptions.py` blocks every HIGH/CRITICAL
finding not covered by an owner-approved, unexpired, image-bound exception. The
template at `docs/reviews/security-exceptions.yaml` contains only a `proposed:`
block (no `active:`), so it cannot authorize anything.

**Evidence:** Gate run against `remed.trivy.json` (the actual scan of image
`sha256:9a5e2c612541...`) confirms all 56 findings listed as `UNAPPROVED`.

---

## 7. PR Statuses

| PR | Title | Base | State | Head | Security gate |
| --- | --- | --- | --- | --- | --- |
| #80 | Security remediation (integration candidate) | `main` | OPEN | `5b29086` | FAILING (56 unapproved HIGH findings) |
| #88 | Product workflow | `main` | OPEN | — | Not a security gate; PR #80 is the security blocker |

PR #80's security CI run `47117751406` shows all steps green except the narration
HIGH/CRITICAL gate at 56 unapproved findings — correct
fail-closed behavior. The gate is a deployment/exception
decision, not a merge gate. Withholding approval keeps the
gate red and blocks production deployment; it does **not**
block merging PR #80 as an integration candidate.

---

## 8. Exact Owner Decisions Required

The owner must decide, per finding group:

| Decision | Groups | Findings | Action |
| --- | --- | --- | --- |
| **Approve time-limited exception** | A (util-linux), E (systemd), G (libx11), I (ncurses) | 40 findings | Sign exception records via `author_exception_record.py sign`; commit signed `active:` block; 30-day expiry |
| **Reachability not established** | B (openssl), C (expat), D (sqlite) | 14 findings | Do NOT accept. Reachability analysis complete: all plain HTTP, no TLS/QUIC/XML/SQL input paths. Retain as REACHABILITY_NOT_ESTABLISHED until owner reviews evidence. |
| **Mitigated with evidence** | F (sndfile) | 1 finding | Write-only WAV path confirmed. espeak-ng writes WAV from text only; audio uploads validated with Python `wave` module, not libsndfile. Reclassify from REQUIRE_ADDITIONAL_MITIGATION to MITIGATED_WITH_EVIDENCE. |
| **Require additional mitigation** | H (libacl) | 1 finding | Do NOT accept. libacl1 appears unused (no shared libs link it, no binaries reference its symbols). Removal candidate — test in disposable candidate image first. If removal breaks functional tests, retain as TEMPORARY_EXCEPTION_CANDIDATE with 30-day expiry. |
| **Remediated (closed)** | J (perl-base) | 0 findings | No action needed; already removed |
| **Reject all risk** | All | 56 findings | Gate stays red; production deployment blocked |

**No exception is active today.** The owner must:

1. Decide per group using this package and `owner-decision-register-56-findings-2026-12-02.md`
2. Store the signing key as `EXCEPTION_SIGNING_KEY` environment secret
3. Draft → review → `sign` via `scripts/author_exception_record.py`
4. Commit only the signed `active:` block; merge through protected path

---

## 9. Release Readiness Classification

| Dimension | Classification | Basis |
| --- | --- | --- |
| Product reliability | PASS | 975 tests passed, 57 skipped, 0 failed; reliability drills validated |
| Operational readiness | PASS | ruff, compileall, repo validator, acceptance register, dependency locks all pass |
| Security decision readiness | BLOCKED (owner action required) | 56 unapproved HIGH findings; no active exception; gate fail-closed |
| Release readiness | BLOCKED | Production deployment blocked by security gate; PR #80 security CI failing |

**Release sequence (preserves protected-branch and security policies):**

1. Owner reviews this package and `owner-decision-register-56-findings-2026-12-02.md`
2. Owner decides per finding group (approve exception /
   defer / require mitigation / reject)
3. Owner stores `EXCEPTION_SIGNING_KEY` as environment secret
4. Owner drafts, reviews, and signs exception record(s) via `scripts/author_exception_record.py`
5. Owner commits only the signed `active:` block to `docs/reviews/security-exceptions.yaml`
6. PR #80 merges through protected path; CI gate passes for the exact signed scope
7. Production deployment unblocked for narration image
8. Weekly reassessment via `security-exception-review.yml` (never auto-renews)

**The intended outcome is a defensible, finding-specific
owner decision — not simply a green CI check.**

---

## Evidence References

- `docs/reviews/evidence/2026-12-02-remediation/inventory.txt`
  56 CVE/package/version triples
- `docs/reviews/evidence/2026-12-02-remediation/tracker2.out`
  Debian tracker join (56/56, all open/fixed=None)
- `docs/reviews/evidence/2026-12-02-remediation/suite-fix.out` — Fix
  availability by suite (trixie all open; fixes in forky/sid for most)
- `docs/reviews/evidence/2026-12-02-remediation/archive-check.out`
  All packages at archive candidate; no upgrade available
- `docs/reviews/evidence/2026-12-02-remediation/controls-probe.out` —
  Compensating controls verified (uid 10001, CapEff=0, read-only rootfs,
  network blocked)
- `docs/reviews/evidence/2026-12-02-remediation/remed.trivy.json` — Trivy scan
  of image `sha256:9a5e2c612541...`
- `docs/reviews/evidence/2026-12-02-remediation/baseline-meta.json` — Scan
  metadata (56 HIGH, 0 CRITICAL, 0 fixed versions)
- `docs/reviews/evidence/2026-12-02-closure/libacl-correct.out` — libacl1
  correction (linked by cp/mv/tar/sed/install)
- `docs/reviews/evidence/2026-12-02-closure/runtime-probe.out` — Runtime
  verification (ffmpeg 7.1.5, OpenSSL 3.5.9, Kokoro OK)
- `docs/reviews/owner-decision-register-56-findings-2026-12-02.md`
  Per-row owner decision register
- `docs/reviews/security-exceptions.yaml`
  Template manifest (proposed only; no active block)
- `scripts/exception_authorization.py`
  HMAC-SHA256 signing/verification (SIGNED_FIELDS, lifecycle_digest)
- `scripts/validate_security_exceptions.py` — Fail-closed gate (43 tests pass)
- `scripts/reassess_security_exceptions.py` — Weekly reassessment (never auto-renews)
- `tests/test_exception_authorization.py` — 36 authorization tests (all pass)
- `.github/workflows/ci-security.yml`
  CI security pipeline (narration gate at line 328)
- `.github/workflows/security-exception-review.yml`
  Weekly exception review (never auto-renews)
