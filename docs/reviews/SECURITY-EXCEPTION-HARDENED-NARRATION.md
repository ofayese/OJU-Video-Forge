# SecurityException Proposal — Hardened Narration Worker (FFmpeg 7.1.5 + Kokoro)

**Status: PROPOSAL ONLY — NOT OWNER APPROVAL.** This document prepares a
narrowly scoped exception for owner review. It does not grant an exception, does
not modify the CI HIGH/CRITICAL gate, and must not be treated as risk
acceptance. The gate remains blocking.

- **Image:** `oju-narration-hardened:candidate` = `sha256:651572dec30af0aaf1c218a122fe68337a76fe85663e1de120b3a6aa70229b0f`
- **OCI revision:** `99fc0108595aacd945f1062bd28f8738f87359b5`
- **Base:** `python:3.12-slim-trixie` (Debian 13.8, patched)
- **FFmpeg:** 7.1.5 built from pinned source, `--disable-network`, `file,pipe` protocols only
- **Scan:** Trivy 0.76.2, `--scanners vuln`, 2026-12-01

## 1. Summary

| Severity | Count | Disposition |
| --- | --- | --- |
| CRITICAL | 0 | none |
| HIGH | 61 | no upstream fix; base-OS; compensating controls; exception requested |
| MEDIUM | 124 | no upstream fix; base-OS; tracked, not in this exception |
| LOW | 92 | no upstream fix; base-OS; tracked |
| UNKNOWN | 18 | no upstream fix; base-OS; tracked |
| python-pkg | 6 | all `pip` MEDIUM/LOW; no safe fix (see §4) |

**0 FFmpeg/libav findings. 0 torch/transformers/kokoro/spacy/numpy findings.**
The from-source FFmpeg and its linked libraries (libx264, libfreetype, libharfbuzz,
libfontconfig, zlib, libsqlite3, openssl) contribute no *ffmpeg-attributed* CVEs;
the residual HIGH set is entirely the Debian base userland.

## 2. HIGH findings — no fixed version available

Every HIGH finding has an empty `FixedVersion` in the Trivy database: Debian has
not yet published a patched build for these. They cannot be remediated by an
upgrade, and removing the owning packages would break the base image (util-linux,
ncurses, perl-base, libsystemd are required by the Python runtime and coreutils).

| Component (packages) | CVEs | Installed | Fixed | Runtime reachability |
| --- | --- | --- | --- | --- |
| util-linux (bsdutils, mount, login, libuuid1, libsmartcols1, util-linux, liblastlog2-2, libmount1, libblkid1) | CVE-2026-76642, -78408, -78409, -78410 | 2.41.5-0+deb13u1 | none | `mount`/`login` not invoked by the worker; `libuuid1`/`libblkid1` linked but not on the media path |
| libexpat1 | CVE-2026-113351, -115506, -117610, -118370 | 2.9.0-1~deb13u1 | none | XML parsing not used at render time |
| libsqlite3-0 | CVE-2026-119373, -119374, -119379 | 3.46.1-7+deb13u2 | none | linked by ffmpeg/python; no attacker-controlled SQL |
| openssl / libssl3t64 / openssl-provider-legacy | CVE-2026-107494, -124709 | 3.5.9-1~deb13u1 | none | no network; TLS not exercised |
| ncurses (libncursesw6, ncurses-bin, ncurses-base, libtinfo6) | CVE-2025-69720 | 6.5+20250216-2 | none | terminal UI not used |
| libacl1 | CVE-2026-54369 | 2.3.2-2+b1 | none | POSIX ACLs not exercised |
| libx11 (libx11-6, libx11-data, libx11-xcb1) | CVE-2026-88806 | 1.8.12-1 | none | no X server; headless |
| libudev1 / libsystemd0 | CVE-2026-16742 | 257.13-1~deb13u1 | none | systemd/udev not running in container |
| perl-base | CVE-2026-9538 | 5.40.1-6+deb13u1 | none | perl not invoked |
| libsndfile1 | CVE-2026-37555 | 1.2.2-2+deb13u1 | none | audio I/O via soundfile; input is owner-provided media |

## 3. Compensating controls (apply to all HIGH)

- **Non-root:** worker runs `USER 10001:10001`; no privileged operations.
- **No network egress for media:** FFmpeg built `--disable-network`; only `file,pipe` protocols.
- **Read-only models:** Kokoro/ASR models mounted `:ro`; the worker cannot modify a model it speaks from.
- **Resource limits:** `mem_limit 4g`, `pids_limit 128`, tmpfs `/tmp` noexec,nosuid.
- **Private network:** media stays on private Docker volumes/networks; nothing leaves the host.
- **Input trust boundary:** media is owner-provided; the render path validates duration/codec/geometry and rejects malformed input (proven by `test_probe_rejects_corrupt_video_bytes`).

## 4. Python findings — `pip` 25.0.1 (6 MEDIUM/LOW)

| CVE | Severity | Fixed (per DB) |
| --- | --- | --- |
| CVE-2025-8869 | MEDIUM | 25.3 |
| CVE-2026-13346 | MEDIUM | 26.2.0 |
| CVE-2026-3219 | MEDIUM | 26.1 |
| CVE-2026-6357 | MEDIUM | 26.1 |
| CVE-2026-8643 | MEDIUM | 26.1.2 |
| CVE-2026-1703 | LOW | 26.0 |

**No safe fix.** pip is a build-time installer, never invoked at render time.
Upgrading to the DB "fixed" version (26.2.0) was attempted and **reverted**: it
introduced 1 CRITICAL + 5 HIGH + 3 additional python findings (newer pip carries
newly disclosed CVEs). Keeping 25.0.1 is the lower-risk state. Residual risk is
build-time only and does not touch the runtime attack surface.

## 5. Residual risk

- HIGH: base-OS, no fix, non-runtime-reachable for the listed components under the
  controls above. Residual risk: **Low** for the narration render path.
- python (pip): build-time only. Residual risk: **Low**.
- The exception, if granted, is scoped to this image digest and these components
  only. It does not cover future images and must be re-evaluated on each rebuild.

## 6. Requested owner action

1. Review this proposal; open a `SecurityException` issue/PR with this content.
2. Grant or deny the exception explicitly. Absent explicit approval, the HIGH/CRITICAL
   CI gate stays **blocking** and this image is not mergeable.
3. Re-evaluate on the next base-image refresh (Debian point release) when fixes land.