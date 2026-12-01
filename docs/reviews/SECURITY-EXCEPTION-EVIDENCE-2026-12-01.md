# SecurityException — Machine-Readable Inventory & Corrected Gate

These artifacts are the verified inputs for the owner's risk decision. None of
them approves anything.

| File                                      | Purpose                                                |
| ----------------------------------------- | ------------------------------------------------------ |
| `security-exception-inventory.json`       | Verified 61-HIGH inventory with the required fields    |
| `security-exceptions.yaml`                | Reviewed proposal (a **template**, `status: proposed`) |
| `scripts/validate_security_exceptions.py` | Corrected exception-aware gate (fail-closed)           |
| `tests/test_security_exception_gate.py`   | 20 regression tests for that gate                      |

## What changed from `b91507d`

The inventory and the gate at `b91507d` could not support an owner decision:

1. **Fix availability was misreported.** The committed inventory set
   `fix_available: false` for all 61 HIGH findings on the strength of an empty
   Trivy `FixedVersion`. That field describes the _Debian trixie_ archive only.
   Debian's security tracker shows a fixed version in `forky`/`sid` for 60 of
   the 61, each marked `<no-dsa>` or `<postponed>` for trixie — i.e. **deferred**,
   not unavailable. Only `libsndfile1` CVE-2026-37555 is genuinely unfixed
   upstream. Consequence: the exception as written would have frozen 60
   remediable findings for 30 days.

2. **The gate trusted the wrong block.** `load_exceptions()` read
   `data.get("proposed") or data.get("active")`, so an unapproved `proposed:`
   block shadowed an approved one. Because the shipped manifest only has
   `proposed:`, the gate could never pass; had an `active:` block been added
   later, the stale `proposed:` block would have silently won.

3. **Installed versions were never compared.** `load_findings()` dropped
   `InstalledVersion`, and coverage matched on `(cve, component)` only, so a
   manifest could exempt a different package build than the one scanned.

4. **A newly available fix did not block.** Remediable findings stayed exempt
   because `FixedVersion` was discarded.

5. **Missing/malformed inputs traced back** instead of exiting 1 with a reason.

## Fail-closed behaviour (15/15 scenarios)

Measured against a real Trivy 0.76.2 scan of the candidate image: 15/15 on the
corrected gate, 12/15 on the `b91507d` gate. The three that regressed were
"fix became available", "altered installed version", and "OCI revision changed".

## Verification limits (recorded, not hidden)

- The hardened Dockerfile (`services/narration/Dockerfile.ffmpeg-hardened`) is
  referenced by **no** CI workflow and by **no** compose file. CI builds
  `services/narration/Dockerfile`, which is bookworm + distro FFmpeg 5.1.9. The
  candidate image is therefore **not reproducible from CI as configured**, and
  its digest is not bound to the source checkpoint by any build that CI runs.
- `libexpat1` **is** a direct dependency of the shipped `/usr/local/bin/ffmpeg`
  and `ffprobe` (via `libfontconfig.so.1`). The proposal's claim that FFmpeg
  links none of the affected libraries is incorrect. The XML parser is
  initialised for the `drawtext` filter used by narration, but the only XML it
  reads is the root-owned, read-only `/etc/fonts/fonts.conf`, so no untrusted
  document reaches it.
- `soundfile` 0.14.0 loads its **own bundled** `libsndfile_x86_64.so`, not the
  system `libsndfile1` that the CVE is attributed to.
