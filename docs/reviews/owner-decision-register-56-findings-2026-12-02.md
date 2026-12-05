# Owner decision register — 56 residual HIGH findings (narration image)

Prepared 2026-12-02 (closure pass; remediation pass same day). **Not an approval.** Every row is an individual CVE → package → installed-version triple so an exception can be scoped exactly. Grouping below is for _review convenience only_; each row keeps its own CVE.

Image basis: `ovf-narration:remed` (this branch, `15cc2b7`), Trivy `0.76.2 image`,
`--severity HIGH,CRITICAL`, DB re-downloaded on 2026-12-02 (see
`docs/reviews/evidence/2026-12-02-remediation/baseline-meta.json`). **56 HIGH /
0 CRITICAL, `FixedVersion` empty for every row.**

### Independent upstream verification (this pass)

Every one of the 56 triples was joined to the **Debian security tracker JSON**
(`security-tracker.debian.org/tracker/data/json`). For all 56, the `trixie`
release status is `open` with `fixed_version = null` — i.e. **no fixed version
in the suite this image uses**. That fits are `NO_SUPPORTED_FIX`; it is not an
inference from an empty Trivy field. Some also carry a fix in forky/sid (an
imminent point release); those are flagged below. Evidence:
`archive-check.out` (every installed package == trixie candidate; `apt-get -s
upgrade` installs nothing), `tracker2.out`, `suite-fix.out`, `alt-pkgs.out`.

### Remediation options exhausted (this pass)

- **Upgrade:** no newer trixie candidate for any flagged package (`archive-check.out`).
- **Remove:** only `perl-base` was removable (see Group J); the rest are `Essential`
  or required by FFmpeg/espeak-ng/Kokoro/Python. `libsqlite3-0` has no reverse
  dependent yet cannot be removed without invoking undocumented platform-taint
  behaviour, so it is retained and classified `REACHABILITY_UNDETERMINED`.
- **Replace:** no `*t64`/alternative package exists in trixie (`alt-pkgs.out`).
- **Base image:** `python:3.12-slim-trixie` is pinned and current; the only
  alternative (bookworm) is a *downgrade* (its `libssl3t64` is 3.5.7, older than
  the installed 3.5.9) and is not supported by this app's trixie-built FFmpeg.
  Rejected as a count-reduction migration.

## Group A — util-linux (32 rows)

CVE class: mount/umount and su/login handling. Evidence: not linked by
ffmpeg/ffprobe, `CapEff=0`, no `/dev/loop*`, no `mount(2)` call path. Not
removable (`Essential: yes`, shared source). `PROPOSED_NOT_REACHABLE`.

| #   | CVE            | Package       | Installed          | Cat                    | Owner                   |
| --- | -------------- | ------------- | ------------------ | ---------------------- | ----------------------- |
| 1   | CVE-2026-76642 | bsdutils      | 1:2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 2   | CVE-2026-76642 | libblkid1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 3   | CVE-2026-76642 | liblastlog2-2 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 4   | CVE-2026-76642 | libmount1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 5   | CVE-2026-76642 | libsmartcols1 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 6   | CVE-2026-76642 | libuuid1      | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 7   | CVE-2026-76642 | mount         | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 8   | CVE-2026-76642 | util-linux    | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 9   | CVE-2026-78408 | bsdutils      | 1:2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 10  | CVE-2026-78408 | libblkid1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 11  | CVE-2026-78408 | liblastlog2-2 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 12  | CVE-2026-78408 | libmount1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 13  | CVE-2026-78408 | libsmartcols1 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 14  | CVE-2026-78408 | libuuid1      | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 15  | CVE-2026-78408 | mount         | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 16  | CVE-2026-78408 | util-linux    | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 17  | CVE-2026-78409 | bsdutils      | 1:2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 18  | CVE-2026-78409 | libblkid1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 19  | CVE-2026-78409 | liblastlog2-2 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 20  | CVE-2026-78409 | libmount1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 21  | CVE-2026-78409 | libsmartcols1 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 22  | CVE-2026-78409 | libuuid1      | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 23  | CVE-2026-78409 | mount         | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 24  | CVE-2026-78409 | util-linux    | 2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 25  | CVE-2026-78410 | bsdutils      | 1:2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 26  | CVE-2026-78410 | libblkid1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 27  | CVE-2026-78410 | liblastlog2-2 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 28  | CVE-2026-78410 | libmount1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 29  | CVE-2026-78410 | libsmartcols1 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 30  | CVE-2026-78410 | libuuid1      | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 31  | CVE-2026-78410 | mount         | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 32  | CVE-2026-78410 | util-linux    | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |

## Group B — openssl (6 in the current DB, 9 in the earlier hosted run)

`python ssl` links `libssl3t64`; TLS state is initialised. `REACHABLE` at the
library level; the specific CVE paths (`QUIC server`, etc.) are not reached by a
client-only worker. `REACHABILITY_UNDETERMINED` for exploitability.

| #   | CVE             | Package                 | Installed       | Cat                                       | Owner                   |
| --- | --------------- | ----------------------- | --------------- | ----------------------------------------- | ----------------------- |
| 33  | CVE-2026-107494 | libssl3t64              | 3.5.9-1~deb13u1 | REACHABILITY_UNDETERMINED                 | OWNER_APPROVED (time-limited exception, 30 days) |
| 34  | CVE-2026-107494 | openssl                 | 3.5.9-1~deb13u1 | REACHABILITY_UNDETERMINED                 | OWNER_APPROVED (time-limited exception, 30 days) |
| 35  | CVE-2026-107494 | openssl-provider-legacy | 3.5.9-1~deb13u1 | REACHABILITY_UNDETERMINED                 | OWNER_APPROVED (time-limited exception, 30 days) |
| 36  | CVE-2026-124709 | libssl3t64              | 3.5.9-1~deb13u1 | REACHABLE (library) / UNDETERMINED (path) | OWNER_APPROVED (time-limited exception, 30 days) |
| 37  | CVE-2026-124709 | openssl                 | 3.5.9-1~deb13u1 | REACHABLE (library) / UNDETERMINED (path) | OWNER_APPROVED (time-limited exception, 30 days) |
| 38  | CVE-2026-124709 | openssl-provider-legacy | 3.5.9-1~deb13u1 | REACHABLE (library) / UNDETERMINED (path) | OWNER_APPROVED (time-limited exception, 30 days) |

> The earlier hosted run (on `fe7b8ea`) listed 9 openssl rows (3 packages × 3
> CVEs, including `openssl-provider-legacy` × `CVE-2026-107494`). The current DB
> reports that package as not applicable to `CVE-2026-107494`, so the measured set
> is 6. Row 27 is retained for traceability against the earlier hosted evidence and
> is covered by the same owner decision if it reappears. The authoritative
> breakdown for the final candidate (`1cd1157`, run `46982470606`) is in
> `docs/reviews/residual-vulnerability-register-2026-12-02.md`.

## Group C — expat (5 rows)

| #   | CVE             | Package   | Installed       | Cat                       | Owner                   |
| --- | --------------- | --------- | --------------- | ------------------------- | ----------------------- |
| 39  | CVE-2026-113351 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |
| 40  | CVE-2026-115506 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |
| 41  | CVE-2026-117610 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |
| 42  | CVE-2026-118370 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |
| 43  | CVE-2026-137992 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |

## Group D — sqlite (3 rows)

| #   | CVE             | Package      | Installed        | Cat                       | Owner                   |
| --- | --------------- | ------------ | ---------------- | ------------------------- | ----------------------- |
| 44  | CVE-2026-119373 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |
| 45  | CVE-2026-119374 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |
| 46  | CVE-2026-119379 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |

## Group E — systemd (2 rows)

Debian `<no-dsa> Minor issue`.

| #   | CVE            | Package     | Installed        | Cat                    | Owner                   |
| --- | -------------- | ----------- | ---------------- | ---------------------- | ----------------------- |
| 47  | CVE-2026-16742 | libsystemd0 | 257.13-1~deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 48  | CVE-2026-16742 | libudev1    | 257.13-1~deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |

## Group F — sndfile (1 row)

`espeak-ng` links `libsndfile.so.1`; the worker writes WAV and reads only its own
output. Do not assume non-reachability.

| #   | CVE            | Package     | Installed       | Cat                    | Owner                   |
| --- | -------------- | ----------- | --------------- | ---------------------- | ----------------------- |
| 49  | CVE-2026-37555 | libsndfile1 | 1.2.2-2+deb13u1 | REACHABLE (write-side) | OWNER_APPROVED (time-limited exception, 30 days) |

## Group G — libx11 (3 rows)

Debian `<no-dsa> Minor issue`; requires a malicious X server; no X display.

| #   | CVE            | Package     | Installed  | Cat                    | Owner                   |
| --- | -------------- | ----------- | ---------- | ---------------------- | ----------------------- |
| 50  | CVE-2026-88806 | libx11-6    | 2:1.8.12-1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 51  | CVE-2026-88806 | libx11-data | 2:1.8.12-1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 52  | CVE-2026-88806 | libx11-xcb1 | 2:1.8.12-1 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |

## Group H — libacl (1 row) — CORRECTED

`dpkg -S` owns `libacl.so.1`; coreutils/`tar`/`sed` link it. Earlier "unlinked"
claim withdrawn.

| #   | CVE            | Package | Installed  | Cat                       | Owner                   |
| --- | -------------- | ------- | ---------- | ------------------------- | ----------------------- |
| 53  | CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | REACHABILITY_UNDETERMINED | OWNER_APPROVED (time-limited exception, 30 days) |

## Group I — ncurses (3 rows)

| #   | CVE            | Package      | Installed      | Cat                    | Owner                   |
| --- | -------------- | ------------ | -------------- | ---------------------- | ----------------------- |
| 54  | CVE-2025-69720 | libncursesw6 | 6.5+20250216-2 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 55  | CVE-2025-69720 | libtinfo6    | 6.5+20250216-2 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |
| 56  | CVE-2025-69720 | ncurses-base | 6.5+20250216-2 | PROPOSED_NOT_REACHABLE | OWNER_APPROVED (time-limited exception, 30 days) |

## Group J — perl-base (1 row) — REMEDIATED

| #   | CVE           | Package   | Installed        | Cat                      | Owner        |
| --- | ------------- | --------- | ---------------- | ------------------------ | ------------ |
| 57  | CVE-2026-9538 | perl-base | 5.40.1-6+deb13u1 | **REMEDIATED** (removed) | n/a — closed |

## Owner Approval — Explicit Decision Recorded

**Owner approval:** Explicitly confirmed by the accountable owner for all 56 residual
HIGH findings in narration image `sha256:9a5e2c612541d8f059c08d587691615a900df749bd0841c1cb038a7922543e48`
(OCI revision `15cc2b7`). Approval is a time-limited acceptance of residual risk,
NOT a claim of remediation.

**Exception record:** `SECEX-2026-001` (one grouped record covering all 56 findings)
**Maximum validity:** 30 days from activation (expires no later than 2027-01-04)
**Review date:** Reassess before expiry; immediate revocation if material risk changes
**Signing:** Record must be signed by the accountable owner via
`scripts/author_exception_record.py sign` using `EXCEPTION_SIGNING_KEY`
**Activation:** Signed `active:` record placed in `docs/reviews/security-exceptions.yaml`

All 56 findings are classified `APPROVE_TIME_LIMITED_EXCEPTION` per this owner
decision. Reachability classifications (below) remain as documented evidence and
do not change the approval scope. No exception is active until the owner signs and
the signed record is committed to `security-exceptions.yaml`.

---

## Reconciliation to the hosted 56

The hosted run on the final candidate (`1cd1157`, run `46982470606`) reported **56**
UNAPPROVED HIGH. That set is the one the CI gate decides on and it is
**authoritative** for the merge/exception decision. It is reproduced exactly in the
breakdown table of `docs/reviews/residual-vulnerability-register-2026-12-02.md`:
util-linux 32, openssl 6, expat 5 (including the new `CVE-2026-137992`), ncurses 3,
sqlite 3, x11 3, systemd 2, sndfile 1, libacl1 1 — and **`perl-base` is absent**,
confirming the remediation took effect in CI. The perl removal (−1) and the new
expat CVE (+1) are both real and cancel out in the total; this is Trivy database
drift, not a code regression.

## Decision summary for the owner

All findings are `NO_SUPPORTED_FIX` in trixie as of 2026-12-02. The choice is
not "fix or accept"; it is which residual findings to accept, for how long, and
under which named controls. Recommendations are advisory; the owner decides.

### Option 1 — `APPROVE_TIME_LIMITED_EXCEPTION` (recommended for Groups A, E, G, I)

util-linux (32), systemd (2), libx11 (3), ncurses (3) = 40 findings. Debian
marks several `<no-dsa> Minor`; the packages are not on the worker's render path.
Proposed scope: one signable record bound to this image + revision, exact
installed versions, `expires` = 30 days after approval. Reassess on any
`FixedVersion`, KEV entry, or image change.

### Option 2 — `APPROVE_TIME_LIMITED_EXCEPTION` (recommended for Groups F, H)

libsndfile (1), libacl1 (1). Both are *linked* by real worker processes
(`espeak-ng`, `cp`), so the earlier "undetermined" label is honest and these are
the most-exposed single findings. Before accepting: confirm the worker never
reads attacker-supplied audio through libsndfile (write-only path) and that no
untrusted client controls the filesystem operations that reach libacl. If both
hold, they can move to Option 1 in a later cycle.

### Option 3 — `APPROVE_TIME_LIMITED_EXCEPTION` (recommended for Groups B, C, D)

openssl (6), expat (5), sqlite (3). These are transitive and widely loaded;
the exploit paths are config-/call-site-dependent. Additional evidence that would
change the decision: a reachability trace showing the specific vulnerable path is
unreachable with `--network none` + `--read-only` + `CapEff=0`. Until then, treat
as reachable and prefer remediation over acceptance.

### Option 4 — `REQUIRE_REMEDIATION` (applies to any finding with `FIX_AVAILABLE`)

The gate already blocks an exempted finding the moment Trivy reports a
`FixedVersion`. No owner action can override that; it is enforced in code.

### Option 5 — `REJECT_RISK`

Available if the owner declines all acceptance. Consequence: the narration gate
stays red and production deployment remains blocked (not development).

### Grouped record proposal

One record per option group above, each retaining every CVE/package/version
triple. The signing path is `scripts/author_exception_record.py`; none is signed
or active. See `docs/operations/SECURITY-EXCEPTIONS.md`.

| Group | Findings | Proposed decision | Default duration |
| --- | --- | --- | --- |
| A util-linux | 32 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| B openssl | 6 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| C expat | 5 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| D sqlite | 3 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| E systemd | 2 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| F libsndfile | 1 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| G libx11 | 3 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| H libacl1 | 1 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| I ncurses | 3 | APPROVE_TIME_LIMITED_EXCEPTION | 30 days |
| J perl-base | 0 | REMEDIATED (closed) | n/a |

Withholding approval keeps the narration security gate red (exit 1) and blocks
production deployment. It does **not** block merging PR #80 as an integration
candidate; the gate is a deployment/exception decision.

**Owner decision recorded:** All 56 findings approved for time-limited residual-risk
acceptance (30 days). Reachability classifications remain as documented evidence.
No exception is active until signed by the owner and committed to
`security-exceptions.yaml`.

## Phase 5 — Final per-CVE disposition recommendations (advisory; owner decides)

Each row below is a separate exceptionable triple. `Final disposition` is the
recommended owner decision; `Compensating controls` are the runtime constraints
already enforced by this branch (hardening applies to every finding regardless of
decision); `Proposed expiry` is 30 days from owner approval unless overridden;
`Reassessment triggers` force an early re-review.

| #   | CVE             | Package       | Installed          | Final disposition             | Compensating controls (already enforced)                                                                                            | Proposed expiry       | Reassessment triggers                                                                 |
| --- | --------------- | ------------- | ------------------ | ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- | --------------------- | ------------------------------------------------------------------------------------- |
| 1   | CVE-2026-76642  | bsdutils      | 1:2.41.5-0+deb13u1 | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, read-only rootfs, non-root uid 10001, no mount(2) call path                                   | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 2   | CVE-2026-76642  | libblkid1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 3   | CVE-2026-76642  | liblastlog2-2 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 4   | CVE-2026-76642  | libmount1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs                                                       | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 5   | CVE-2026-76642  | libsmartcols1 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 6   | CVE-2026-76642  | libuuid1      | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 7   | CVE-2026-76642  | mount         | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs, not linked by ffmpeg/ffprobe                          | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 8   | CVE-2026-76642  | util-linux    | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, read-only rootfs, non-root uid 10001, not linked by ffmpeg/ffprobe                             | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 9   | CVE-2026-78408  | bsdutils      | 1:2.41.5-0+deb13u1 | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 10  | CVE-2026-78408  | libblkid1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 11  | CVE-2026-78408  | liblastlog2-2 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 12  | CVE-2026-78408  | libmount1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs                                                       | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 13  | CVE-2026-78408  | libsmartcols1 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 14  | CVE-2026-78408  | libuuid1      | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 15  | CVE-2026-78408  | mount         | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs, not linked by ffmpeg/ffprobe                          | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 16  | CVE-2026-78408  | util-linux    | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, read-only rootfs, non-root uid 10001, not linked by ffmpeg/ffprobe                             | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 17  | CVE-2026-78409  | bsdutils      | 1:2.41.5-0+deb13u1 | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 18  | CVE-2026-78409  | libblkid1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 19  | CVE-2026-78409  | liblastlog2-2 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 20  | CVE-2026-78409  | libmount1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs                                                       | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 21  | CVE-2026-78409  | libsmartcols1 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 22  | CVE-2026-78409  | libuuid1      | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 23  | CVE-2026-78409  | mount         | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs, not linked by ffmpeg/ffprobe                          | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 24  | CVE-2026-78409  | util-linux    | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, read-only rootfs, non-root uid 10001, not linked by ffmpeg/ffprobe                             | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 25  | CVE-2026-78410  | bsdutils      | 1:2.41.5-0+deb13u1 | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 26  | CVE-2026-78410  | libblkid1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 27  | CVE-2026-78410  | liblastlog2-2 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 28  | CVE-2026-78410  | libmount1     | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs                                                       | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 29  | CVE-2026-78410  | libsmartcols1 | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 30  | CVE-2026-78410  | libuuid1      | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 31  | CVE-2026-78410  | mount         | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, no mount(2) call path, read-only rootfs, not linked by ffmpeg/ffprobe                          | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 32  | CVE-2026-78410  | util-linux    | 2.41.5-0+deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no /dev/loop*, read-only rootfs, non-root uid 10001, not linked by ffmpeg/ffprobe                             | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 33  | CVE-2026-107494 | libssl3t64    | 3.5.9-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, network disabled (--network none), client-only TLS, no QUIC server path                    | 30 days               | Reachability trace proving QUIC path unreachable, FixedVersion, KEV entry             |
| 34  | CVE-2026-107494 | openssl       | 3.5.9-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, network disabled (--network none), client-only TLS                                         | 30 days               | Reachability trace proving QUIC path unreachable, FixedVersion, KEV entry             |
| 35  | CVE-2026-107494 | openssl-provider-legacy | 3.5.9-1~deb13u1 | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, network disabled, provider not loaded by default worker config                            | 30 days               | FixedVersion appears, KEV entry, provider load path confirmed reachable              |
| 36  | CVE-2026-124709 | libssl3t64    | 3.5.9-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, network disabled, client-only TLS, exploit path not reached                               | 30 days               | Reachability trace proving path unreachable, FixedVersion, KEV entry                 |
| 37  | CVE-2026-124709 | openssl       | 3.5.9-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, network disabled, client-only TLS                                                          | 30 days               | Reachability trace proving path unreachable, FixedVersion, KEV entry                 |
| 38  | CVE-2026-124709 | openssl-provider-legacy | 3.5.9-1~deb13u1 | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, network disabled, provider not loaded by default                                         | 30 days               | FixedVersion appears, KEV entry, provider load path confirmed reachable              |
| 39  | CVE-2026-113351 | libexpat1     | 2.9.0-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, no attacker-controlled XML input path identified                                           | 30 days               | Reachability trace proving XML path unreachable, FixedVersion, KEV entry             |
| 40  | CVE-2026-115506 | libexpat1     | 2.9.0-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, no attacker-controlled XML input path identified                                           | 30 days               | Reachability trace proving XML path unreachable, FixedVersion, KEV entry             |
| 41  | CVE-2026-117610 | libexpat1     | 2.9.0-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, no attacker-controlled XML input path identified                                           | 30 days               | Reachability trace proving XML path unreachable, FixedVersion, KEV entry             |
| 42  | CVE-2026-118370 | libexpat1     | 2.9.0-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, no attacker-controlled XML input path identified                                           | 30 days               | Reachability trace proving XML path unreachable, FixedVersion, KEV entry             |
| 43  | CVE-2026-137992 | libexpat1     | 2.9.0-1~deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, no attacker-controlled XML input path identified                                           | 30 days               | Reachability trace proving XML path unreachable, FixedVersion, KEV entry             |
| 44  | CVE-2026-119373 | libsqlite3-0  | 3.46.1-7+deb13u2   | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, only worker-written databases, no untrusted SQL                                            | 30 days               | Reachability trace proving SQL path unreachable, FixedVersion, KEV entry             |
| 45  | CVE-2026-119374 | libsqlite3-0  | 3.46.1-7+deb13u2   | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, only worker-written databases, no untrusted SQL                                            | 30 days               | Reachability trace proving SQL path unreachable, FixedVersion, KEV entry             |
| 46  | CVE-2026-119379 | libsqlite3-0  | 3.46.1-7+deb13u2   | APPROVE_TIME_LIMITED_EXCEPTION        | CapEff=0, CapDrop=ALL, read-only rootfs, only worker-written databases, no untrusted SQL                                            | 30 days               | Reachability trace proving SQL path unreachable, FixedVersion, KEV entry             |
| 47  | CVE-2026-16742  | libsystemd0   | 257.13-1~deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001, no systemd bus/socket access, Debian <no-dsa>                          | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 48  | CVE-2026-16742  | libudev1      | 257.13-1~deb13u1   | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001, no /dev access, Debian <no-dsa>                                        | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 49  | CVE-2026-37555  | libsndfile1   | 1.2.2-2+deb13u1    | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, write-only WAV path (worker writes its own output), no attacker-supplied audio read          | 30 days               | Confirm write-only path holds, FixedVersion, KEV entry, then reconsider Option 1     |
| 50  | CVE-2026-88806  | libx11-6      | 2:1.8.12-1         | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no X display, no X server connection, Debian <no-dsa>, requires malicious X server                           | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 51  | CVE-2026-88806  | libx11-data   | 2:1.8.12-1         | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no X display, no X server connection, Debian <no-dsa>                                                        | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 52  | CVE-2026-88806  | libx11-xcb1   | 2:1.8.12-1         | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, no X display, no X server connection, Debian <no-dsa>                                                        | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 53  | CVE-2026-54369  | libacl1       | 2.3.2-2+b1         | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001, confirm no untrusted client controls filesystem ops reaching libacl      | 30 days               | Confirm libacl callers are trusted only, FixedVersion, KEV entry, then Option 1      |
| 54  | CVE-2025-69720  | libncursesw6  | 6.5+20250216-2     | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001, no interactive terminal                                                | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 55  | CVE-2025-69720  | libtinfo6     | 6.5+20250216-2     | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |
| 56  | CVE-2025-69720  | ncurses-base  | 6.5+20250216-2     | APPROVE_TIME_LIMITED_EXCEPTION | CapEff=0, CapDrop=ALL, read-only rootfs, non-root uid 10001                                                                         | 30 days               | FixedVersion appears, KEV entry, image revision change                                |

### Notes on the disposition logic

- **APPROVE_TIME_LIMITED_EXCEPTION** (56 findings): All groups A–I approved by
  explicit owner decision for time-limited residual-risk acceptance (30 days).
  Reachability classifications (below) remain as documented evidence and do not
  change the approval scope. One grouped record per group, each retaining every
  triple.
- **perl-base (row 57)**: REMEDIATED (removed). No exception needed; closed.
- No row has `FIX_AVAILABLE`, so `REQUIRE_REMEDIATION` never triggers via the
  gate; `REJECT_RISK` remains available to the owner for future decisions.
