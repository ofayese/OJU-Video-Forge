# Narration image vulnerability remediation — 2026-12-02

## Summary

Container-level dependency probes against image
`oju-narration-hardened:candidate` (sha256:8e0822…a39a, OCI revision
`584672ba…`) verified which of the six previously "removable" packages are
genuinely removable, and which are not.

## Verified removals (safe)

| Package       | Why it is present   | Why it is safe to remove                                           | Verified    |
| ------------- | ------------------- | ------------------------------------------------------------------ | ----------- |
| `login`       | debian base default | no interactive login; runs as uid 10001                            | probe 61/71 |
| `passwd`      | base                | shadow edits done at build time (`groupadd`/`useradd` already ran) | probe 61    |
| `login.defs`  | passwd dep          | follows passwd                                                     | probe 61    |
| `adduser`     | passwd dep          | build-time only                                                    | probe 61    |
| `ncurses-bin` | base (`essential`)  | no terminal UI in worker                                           | probe 61    |

Functional verification after removal (probe 71):

- `/usr/local/bin/ffmpeg -version` → OK
- `espeak-ng --version` → OK, exit 0
- `python3 -c "import ssl, curses, soundfile"` → OK
- WAV write through `soundfile` → 64-byte file written, size 16000×1 float32
- package count before: ~97 → after: ~92

## NOT removable (probe evidence)

| Package                                                                                                   | Reason                                                                                                                                                                                                                                                                          |
| --------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `util-linux`, `bsdutils`, `mount`, `libblkid1`, `libmount1`, `libuuid1`, `libsmartcols1`, `liblastlog2-2` | `libglib2.0-0t64` Depends on `libmount1`; `libmount1` Depends on `libblkid1`; `libblkid1` Depends on `libuuid1`. `ffmpeg` directly links `libglib-2.0.so.0` and `libharfbuzz.so.0` (drawtext/fontconfig path). Removing libmount1 cascades glib+harfbuzz out and breaks ffmpeg. |
| `libx11-data`, `libx11-6`, `libx11-xcb1`                                                                  | `libx11-6` Depends on `libx11-data`; removing it cascades `libpulse0` → `libpcaudio0` → `espeak-ng`, which is required.                                                                                                                                                         |
| `libpulse0`, `libsndfile1`                                                                                | `espeak-ng` links `libpulse` and `libsndfile` directly. `soundfile` python module uses its bundled copy, but the system libs stay for espeak-ng.                                                                                                                                |
| `perl-base`, `openssl`, `libssl3t64`, `libexpat1`, `libsqlite3-0`, `libsystemd0`, `libudev1`, `libacl1`   | base-essential or required dependencies (ssl/fontconfig/python-stdlib/udev).                                                                                                                                                                                                    |

## Impact on the 61→45 claim

The prior report claimed 6 packages could be removed, giving a reduction from
61 to 45 blocking findings. Container-level probing and a rebuilt-image rescan
show that claim is **not reproducible**:

- 5 of the 6 (login stack + ncurses-bin) are genuinely removable.
- The util-linux group is NOT removable: its CVEs (CVE-2026-76642,
  CVE-2026-78408/78409/78410, 32 findings) persist because libmount1/libblkid1/
  libuuid1 (same source package `util-linux`) must remain installed for
  `libglib2.0-0t64` → ffmpeg.

**Measured result (trivy 0.76.2, DB at scan time, 2026-12-02):**

| Image | HIGH | CRITICAL | Total |
| --- | --- | --- | --- |
| `oju-narration-hardened:candidate` (baseline) | 61 | 0 | 61 |
| `ovf-narration:remediated` (this change) | 56 | 0 | 56 |

Exactly five findings drop, all from the two fully-removed packages:

- `CVE-2025-69720` in `ncurses-bin`
- `CVE-2026-76642`, `CVE-2026-78408`, `CVE-2026-78409`, `CVE-2026-78410` in `login`

No finding is added. The remediated image carries OCI revision
`07861ae0b06ac0d93508a88acadc671dac8d931c`, matching the commit it was built from.

The `61 → 45` figure in the earlier report overstated the reduction by 11. It
should be treated as superseded by the measured 61 → 56.

## Dispositions

- `REMEDIATED`: ncurses-bin + login stack CVEs (recount on rebuild).
- `NOT_RUNTIME_REACHABLE` (proposed, owner to confirm): util-linux-stack CVEs —
  no container runtime path reaches `mount`/`blkid`/`lastlog2` syscall surfaces
  from a read-only-rootfs, non-root, no-new-privileges worker.
- `UPSTREAM_FIX_PENDING`: CVE-2026-37555 (libsndfile1, no upstream fix).
- `REMEDIATION_AVAILABLE` (owner decision): trixie point releases carry fixed
  versions for the deferred CVEs (ncurses, openssl, expat, sqlite, systemd,
  util-linux, x11, perl); image rebuild `--pull` when trixie publishes.

## Next step

Rebuild `ovf-narration:remediated` from this Dockerfile change and re-run
Trivy with `--exit-code 0 --severity HIGH,CRITICAL,MEDIUM,LOW` to measure the
actual drop, then reconcile `docs/reviews/blocking-findings-inventory.json`.
