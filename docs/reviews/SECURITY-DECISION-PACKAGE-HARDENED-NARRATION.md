# Security Decision Package — Hardened Narration Worker

**Status: EVIDENCE PACKAGE — NOT RISK ACCEPTANCE.** The owner has not granted
risk acceptance. The HIGH/CRITICAL CI gate remains **blocking** and unchanged.
This package prepares the evidence and a narrowly scoped, 30-day, image-bound
exception mechanism for explicit owner decision.

- **Image:** `sha256:8e08226350e9dd0e4a8799d13ae09475d050f6d4b6cc1b4854672dcdca92a39a`
- **OCI revision:** `584672ba0acee4a90ceb74681bc44d3dbe1e4d68`
- **Scanner:** Trivy 0.76.2, `--scanners vuln`, 2026-12-01
- **Artifacts:** `security-exception-inventory.json` (61 HIGH, machine-readable),
  `security-exceptions.yaml` (proposed, inactive), `scripts/validate_security_exceptions.py`

## 1. Approval matrix (owner decision required)

| Finding class | Count | Fix available | Reachable in render path | Proposed disposition | Owner action |
| --- | --- | --- | --- | --- | --- |
| HIGH — base-OS, not narration-linked | 51 | none | no | accept-with-controls (30 d) | grant / deny |
| HIGH — narration-linked, vulnerable path not exercised | 10 | none | no (see §3) | accept-with-controls (30 d) | grant / deny |
| python `pip` MEDIUM/LOW | 6 | "fixed" exists but upgrade is worse | build-time only | keep 25.0.1; no safe fix | grant / deny |
| CRITICAL | 0 | — | — | none | — |

**No finding is auto-accepted.** Absent explicit owner approval, every HIGH blocks.

## 2. Proposed expiration

- **Hard expiry:** `2026-12-31T23:59:59Z` (30 days from 2026-12-01).
- **Immediate expiration triggers (any one voids the whole exception):**
  1. Material image change — digest != the image above.
  2. Newly available upstream fix — any `FixedVersion` becomes non-empty.
  3. Newly exploitable condition — network enabled, `soundfile.read` added,
     FTS5/session-changeset use, QUIC/TLS enabled, or any capability/privilege
     change (CapEff != 0, NoNewPrivs != 1, user != 10001).
  4. Owner revocation.

## 3. Reachability & exposure (per §4/§5 of the task)

Reachability is established by **code-path analysis**, not by "privately hosted."

- **libsndfile1 CVE-2026-37555** (IMA ADPCM integer overflow): the app calls
  `soundfile.write` only (`speech_providers.py:751`); there is **no**
  `soundfile.read`. The IMA ADPCM reader is never entered. Not reached.
- **libsqlite3-0 CVE-2026-119373/374/379** (FTS5 / session changesets): `sqlite3`
  is imported only to compare `SQLITE_CONSTRAINT_UNIQUE` (`api.py:545`); the
  worker uses PostgreSQL. No FTS5 index, no session changeset. Not reached.
- **openssl CVE-2026-107494/124709** (QUIC DoS / leak): no QUIC; `httpx` calls
  are internal `http://` over the private Docker network. Not reached.
- **ffmpeg** links only libx264/freetype/harfbuzz/fontconfig/z/libc — **none**
  carry a HIGH CVE. The media-processing attack surface is clean.
- **No network:** container network is loopback-only; FFmpeg built
  `--disable-network`. No remotely reachable finding.

**Residual uncertainty (reported per §12):** CISA KEV was checked against the
live catalog (version 2026.11.30, 1810 entries): **0 of the 19 unique HIGH CVEs
are in CISA KEV** — no known exploitation. The live Debian security-tracker page
was not individually fetched; fix availability is taken from the Trivy DB
(sourced from Debian), which is authoritative for "no published fix." This is a
noted limitation, not a silent downgrade.

## 4. Debian fix status (unavailable vs deferred)

All 61 HIGH have an **empty `FixedVersion`** in the Trivy DB snapshot
(2026-12-01): the fix is **unavailable** (Debian has not published a patched
build), not merely **deferred** (published but not pulled). No `apt upgrade`
can remediate them today. Re-evaluate on each Debian point release.

## 5. Effective container controls (independently verified)

Verified by running the image with production-equivalent flags and reading
`/proc` and `/sys`:

| Control | Value |
| --- | --- |
| User | `10001:10001` (non-root) |
| Effective capabilities | `CapEff: 0000000000000000` (all dropped) |
| NoNewPrivs | `1` |
| Memory | `4294967296` (4 GB) |
| pids | `128` |
| `/tmp` | tmpfs `nosuid,nodev,noexec`, 1 GB |
| Model mount | read-only (`ro`) |
| Network | loopback only |

## 6. FFmpeg provenance & linked dependencies (not scanner counts)

- **No distro ffmpeg package** installed (`dpkg` shows none).
- Binary is from-source `/usr/local/bin/ffmpeg` 7.1.5 (7.19 MB), source pinned
  `FFMPEG_SHA256=de668509…` and verified at build (`sha256sum -c`).
- `ldd`: libx264.so.164, libfreetype.so.6, libharfbuzz.so.0, libfontconfig.so.1,
  libz.so.1, libc.so.6 — all Trixie OS libs, no bundled copies.

## 7. CI-compatible exception mechanism (proposed, not wired)

`scripts/validate_security_exceptions.py` enforces, and the gate stays blocking:

- Loads the Trivy JSON; collects every HIGH/CRITICAL.
- An exception is **active** only if `status == approved`, `owner_approval_ref`
  non-empty, `image` == scanned digest, and `expires` in the future.
- Any finding without an active exception -> **exit 1**.
- Any expired exception -> **exit 1**. Any image mismatch -> **exit 1**.
- Verified: unapproved -> 1, approved+valid -> 0, expired -> 1, wrong image -> 1.

### Exact changes required to enforce (do NOT apply until owner approves the policy)

1. Owner sets `status: approved` and `owner_approval_ref: <issue/PR>` in
   `docs/reviews/security-exceptions.yaml`.
2. CI adds a step after the existing Trivy gate:
   `python scripts/validate_security_exceptions.py --trivy <json> --exceptions docs/reviews/security-exceptions.yaml --image <digest>`.
3. The existing HIGH/CRITICAL gate command is **unchanged**; the new step only
   runs when an exception file is present and only narrows (never widens) pass.
4. On expiry or digest change the step fails closed automatically.

This does not turn the gate informational: with no approved exception the step
exits 1 for every HIGH/CRITICAL.

## 8. Residual-risk assessment

- Narration render path: **Low** — no reachable HIGH, non-root, no network,
  read-only models, resource-limited, input validated.
- Build-time (pip): **Low** — installer never invoked at render time.
- Verification gaps (KEV, live Debian tracker): **Open** — tracked as blockers
  to a fully complete evidence set, not silently downgraded.

## 9. Remaining owner approvals

1. Grant or deny the 30-day exception (`security-exceptions.yaml`).
2. Approve the CI policy change (add the validator step) — separate from the
   exception itself.
3. Acknowledge the two verification gaps (KEV, live Debian tracker) or request
   they be closed before approval.