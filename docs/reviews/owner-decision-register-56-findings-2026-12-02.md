# Owner decision register — 56 residual HIGH findings (narration image)

Prepared 2026-12-02 (closure pass). **Not an approval.** Every row is an individual
CVE → package → installed-version triple so an exception can be scoped exactly.
Grouping below is for _review convenience only_; each row keeps its own CVE.

Image basis: `ovf-narration:closure2` (this branch, `fe7b8ea` + Dockerfile change),
Trivy 0.76.2, `--severity HIGH,CRITICAL`. `FixedVersion` is empty for every row on
the pinned trixie base. Verified 2026-12-02.

Decision vocabulary: `REMEDIATED`, `FIX_AVAILABLE`, `UPSTREAM_FIX_PENDING`,
`REACHABLE`, `PROPOSED_NOT_REACHABLE`, `REACHABILITY_UNDETERMINED`,
`OWNER_DECISION_REQUIRED`, `APPROVED_EXCEPTION` (only if already authorised).

Status for every row below: **`UPSTREAM_FIX_PENDING` → `OWNER_DECISION_REQUIRED`**.
No exception is active.

## Group A — util-linux (24 rows)

CVE class: mount/umount and su/login handling. Evidence: not linked by
ffmpeg/ffprobe, `CapEff=0`, no `/dev/loop*`, no `mount(2)` call path. Not
removable (`Essential: yes`, shared source). `PROPOSED_NOT_REACHABLE`.

| #   | CVE            | Package       | Installed          | Cat                    | Owner                   |
| --- | -------------- | ------------- | ------------------ | ---------------------- | ----------------------- |
| 1   | CVE-2026-76642 | bsdutils      | 1:2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 2   | CVE-2026-76642 | libblkid1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 3   | CVE-2026-76642 | liblastlog2-2 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 4   | CVE-2026-76642 | libmount1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 5   | CVE-2026-76642 | libsmartcols1 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 6   | CVE-2026-76642 | libuuid1      | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 7   | CVE-2026-76642 | mount         | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 8   | CVE-2026-76642 | util-linux    | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 9   | CVE-2026-78408 | bsdutils      | 1:2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 10  | CVE-2026-78408 | libblkid1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 11  | CVE-2026-78408 | liblastlog2-2 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 12  | CVE-2026-78408 | libmount1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 13  | CVE-2026-78408 | libsmartcols1 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 14  | CVE-2026-78408 | libuuid1      | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 15  | CVE-2026-78408 | mount         | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 16  | CVE-2026-78408 | util-linux    | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 17  | CVE-2026-78409 | bsdutils      | 1:2.41.5-0+deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 18  | CVE-2026-78409 | libblkid1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 19  | CVE-2026-78409 | liblastlog2-2 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 20  | CVE-2026-78409 | libmount1     | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 21  | CVE-2026-78409 | libsmartcols1 | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 22  | CVE-2026-78409 | libuuid1      | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 23  | CVE-2026-78409 | mount         | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 24  | CVE-2026-78409 | util-linux    | 2.41.5-0+deb13u1   | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |

## Group B — openssl (6 in the current DB, 9 in the earlier hosted run)

`python ssl` links `libssl3t64`; TLS state is initialised. `REACHABLE` at the
library level; the specific CVE paths (`QUIC server`, etc.) are not reached by a
client-only worker. `REACHABILITY_UNDETERMINED` for exploitability.

| #   | CVE             | Package                 | Installed       | Cat                                       | Owner                   |
| --- | --------------- | ----------------------- | --------------- | ----------------------------------------- | ----------------------- |
| 25  | CVE-2026-107494 | libssl3t64              | 3.5.9-1~deb13u1 | REACHABILITY_UNDETERMINED                 | OWNER_DECISION_REQUIRED |
| 26  | CVE-2026-107494 | openssl                 | 3.5.9-1~deb13u1 | REACHABILITY_UNDETERMINED                 | OWNER_DECISION_REQUIRED |
| 27  | CVE-2026-107494 | openssl-provider-legacy | 3.5.9-1~deb13u1 | REACHABILITY_UNDETERMINED                 | OWNER_DECISION_REQUIRED |
| 28  | CVE-2026-124709 | libssl3t64              | 3.5.9-1~deb13u1 | REACHABLE (library) / UNDETERMINED (path) | OWNER_DECISION_REQUIRED |
| 29  | CVE-2026-124709 | openssl                 | 3.5.9-1~deb13u1 | REACHABLE (library) / UNDETERMINED (path) | OWNER_DECISION_REQUIRED |
| 30  | CVE-2026-124709 | openssl-provider-legacy | 3.5.9-1~deb13u1 | REACHABLE (library) / UNDETERMINED (path) | OWNER_DECISION_REQUIRED |

> The earlier hosted run (on `fe7b8ea`) listed 9 openssl rows (3 packages × 3
> CVEs, including `openssl-provider-legacy` × `CVE-2026-107494`). The current DB
> reports that package as not applicable to `CVE-2026-107494`, so the measured set
> is 6. Row 27 is retained for traceability against the earlier hosted evidence and
> is covered by the same owner decision if it reappears. The authoritative
> breakdown for the final candidate (`1cd1157`, run `46982470606`) is in
> `docs/reviews/residual-vulnerability-register-2026-12-02.md`.

## Group C — expat (4 rows)

| #   | CVE             | Package   | Installed       | Cat                       | Owner                   |
| --- | --------------- | --------- | --------------- | ------------------------- | ----------------------- |
| 31  | CVE-2026-113351 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |
| 32  | CVE-2026-115506 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |
| 33  | CVE-2026-117610 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |
| 34  | CVE-2026-118370 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |
| 49  | CVE-2026-137992 | libexpat1 | 2.9.0-1~deb13u1 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |

## Group D — sqlite (3 rows)

| #   | CVE             | Package      | Installed        | Cat                       | Owner                   |
| --- | --------------- | ------------ | ---------------- | ------------------------- | ----------------------- |
| 35  | CVE-2026-119373 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |
| 36  | CVE-2026-119374 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |
| 37  | CVE-2026-119379 | libsqlite3-0 | 3.46.1-7+deb13u2 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |

## Group E — systemd (2 rows)

Debian `<no-dsa> Minor issue`.

| #   | CVE            | Package     | Installed        | Cat                    | Owner                   |
| --- | -------------- | ----------- | ---------------- | ---------------------- | ----------------------- |
| 38  | CVE-2026-16742 | libsystemd0 | 257.13-1~deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 39  | CVE-2026-16742 | libudev1    | 257.13-1~deb13u1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |

## Group F — sndfile (1 row)

`espeak-ng` links `libsndfile.so.1`; the worker writes WAV and reads only its own
output. Do not assume non-reachability.

| #   | CVE            | Package     | Installed       | Cat                    | Owner                   |
| --- | -------------- | ----------- | --------------- | ---------------------- | ----------------------- |
| 40  | CVE-2026-37555 | libsndfile1 | 1.2.2-2+deb13u1 | REACHABLE (write-side) | OWNER_DECISION_REQUIRED |

## Group G — libx11 (3 rows)

Debian `<no-dsa> Minor issue`; requires a malicious X server; no X display.

| #   | CVE            | Package     | Installed  | Cat                    | Owner                   |
| --- | -------------- | ----------- | ---------- | ---------------------- | ----------------------- |
| 41  | CVE-2026-88806 | libx11-6    | 2:1.8.12-1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 42  | CVE-2026-88806 | libx11-data | 2:1.8.12-1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 43  | CVE-2026-88806 | libx11-xcb1 | 2:1.8.12-1 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |

## Group H — libacl (1 row) — CORRECTED

`dpkg -S` owns `libacl.so.1`; coreutils/`tar`/`sed` link it. Earlier "unlinked"
claim withdrawn.

| #   | CVE            | Package | Installed  | Cat                       | Owner                   |
| --- | -------------- | ------- | ---------- | ------------------------- | ----------------------- |
| 44  | CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | REACHABILITY_UNDETERMINED | OWNER_DECISION_REQUIRED |

## Group I — ncurses (3 rows)

| #   | CVE            | Package      | Installed      | Cat                    | Owner                   |
| --- | -------------- | ------------ | -------------- | ---------------------- | ----------------------- |
| 45  | CVE-2025-69720 | libncursesw6 | 6.5+20250216-2 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 46  | CVE-2025-69720 | libtinfo6    | 6.5+20250216-2 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |
| 47  | CVE-2025-69720 | ncurses-base | 6.5+20250216-2 | PROPOSED_NOT_REACHABLE | OWNER_DECISION_REQUIRED |

## Group J — perl-base (1 row) — REMEDIATED

| #   | CVE           | Package   | Installed        | Cat                      | Owner        |
| --- | ------------- | --------- | ---------------- | ------------------------ | ------------ |
| 48  | CVE-2026-9538 | perl-base | 5.40.1-6+deb13u1 | **REMEDIATED** (removed) | n/a — closed |

## Reconciliation to the hosted 56

The hosted run on the final candidate (`1cd1157`, run `46982470606`) reported **56**
UNAPPROVED HIGH. That set is the one the CI gate decides on and it is
**authoritative** for the merge/exception decision. It is reproduced exactly in the
breakdown table of `docs/reviews/residual-vulnerability-register-2026-12-02.md`:
util-linux 24, openssl 6, expat 5 (including the new `CVE-2026-137992`), ncurses 3,
sqlite 3, x11 3, systemd 2, sndfile 1, libacl1 1 — and **`perl-base` is absent**,
confirming the remediation took effect in CI. The perl removal (−1) and the new
expat CVE (+1) are both real and cancel out in the total; this is Trivy database
drift, not a code regression.

## Decision summary for the owner

1. **Immediate remediation available:** none (no `FixedVersion` in trixie).
2. **Reachable, no supported fix:** CVE-2026-37555 (libsndfile, write-side),
   openssl library present on a live TLS path.
3. **Evidence suggests limited reachability:** util-linux (24), libx11 (3),
   systemd (2), ncurses (3) — Debian `<no-dsa>` for several.
4. **Reachability undetermined:** expat (5), sqlite (3), libacl1 (1), openssl
   CVE-specific paths.
5. **Additional mitigating controls:** keep `--read-only`, `--cap-drop ALL`,
   `no-new-privileges`, uid 10001, no inbound listener, no mount/X/QUIC paths;
   operator-supplied media is the only untrusted input.
6. **Eligible for proposed, time-limited acceptance:** the `<no-dsa>` groups
   (util-linux, libx11, systemd, ncurses) on the evidence above — subject to the
   owner's written decision and the revocation triggers in the register.

Withholding approval keeps the narration security gate red (exit 1) and blocks
production deployment. It does **not** block merging PR #80 as an integration
candidate; the gate is a deployment/exception decision.
