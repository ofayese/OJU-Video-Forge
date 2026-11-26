# INC-2026-11-26 — Narration diagnostic probe wrote to a live database

**Status:** Contained — records preserved, not repaired. Quarantine enforcement **pending**.
**Owner decision:** Option C (preserve contaminated records; exclude from acceptance evidence).
**Implementation checkpoint under separate provenance:** `09dbb15` (inference-admission fix).

This document records an incident. It does **not** declare the affected data trustworthy.
Raw row-level evidence is retained outside the repository (see _Evidence location_); only
sanitized facts appear here, per `docs/governance/EVIDENCE-CLASSIFICATION.md`.

## 1. Identifiers

| Item                       | Value                                                                                 |
| -------------------------- | ------------------------------------------------------------------------------------- |
| Incident ID                | `INC-2026-11-26-narration-probe-write`                                                |
| Discovery                  | 2026-11-26, during the admission-defect investigation                                 |
| Project                    | `testproject-1` (`2f7db182-5237-40d9-b001-4009e97263e6`)                              |
| Media                      | `reset-app-registration.mp4` (`b7b806f2-1410-41df-8c51-cfa5dfdb35d2`)                 |
| **Contaminated narration** | **`c597c93a-6e01-46b3-b30f-15351b482bd5`**                                            |
| Original failed job        | `3c6cbe2a-7a8e-466f-aec4-5c44b10d101f` (status `failed`, `inference_telemetry_stale`) |
| Prior failed job           | `4f2370e5-4881-4c4c-932d-9f7b30c267d7`                                                |

## 2. Original vs observed state

| Object                | Before (original failure)                | Observed after incident                                                                                       |
| --------------------- | ---------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| Narration `stage`     | `failed`                                 | `awaiting_procedure_review`                                                                                   |
| Narration `error`     | `inference_telemetry_stale`              | unchanged                                                                                                     |
| Narration `revision`  | `0`                                      | `2`                                                                                                           |
| Narration `analysis`  | none (never populated)                   | synthetic: 3 frames (`frame-0..2`), synthetic OCR text, procedure `status=pending`, 3 empty-description steps |
| `narration_revisions` | none                                     | two rows (revisions 1, 2), `approved_by` NULL                                                                 |
| Job row               | `failed` / `inference_telemetry_stale`   | **unchanged**                                                                                                 |
| Audit trail (job)     | 4 worker events from the real failed run | **unchanged** — no probe events written                                                                       |

## 3. Exact unauthorized operation

A diagnostic probe executed `narration_jobs.execute()` inside the running render-worker
container, using the worker's own production `SessionLocal` and the real PostgreSQL
instance, in order to prove the corrected admission classification reached scene
analysis and OCR on real data.

The probe stubbed `narration_jobs.stage()` (preventing audit writes) and stubbed
`narration_jobs.register()` (preventing artifact registration), then called
`db.rollback()` at the end. It missed that the analysis phase **commits internally**
before returning, so the narration update and two `narration_revisions` inserts were
persisted.

## 4. Confirmed database changes

- `narrations.c597c93a…`: `stage`, `revision`, `analysis` updated (table above).
- `narration_revisions`: 2 rows inserted for that narration.

## 5. Confirmed unchanged (important scoping)

- Job `3c6cbe2a…`: status, error, and timestamps unchanged.
- `audit_events`: no probe-authored rows; original 4 events intact.
- `workflow_artifacts`: **zero rows** for job `3c6cbe2a…` — the `register()` stub held.
- Artifact volume: **no files** created for job `3c6cbe2a…` (verified by directory
  listing and `find` for `analysis.json`).
- Media asset, checksum, storage object: unchanged.
- `reviews`: no review rows for this job; no approval was recorded.
- Authentication sessions, project membership, telemetry files, other projects: unchanged.
- No narration job was dispatched or executed by the probe; no job status transitioned.

## 6. Root cause

Two failures compounding:

1. **Defect (fixed at `09dbb15`).** Every narration phase was wrapped in
   `heavy_inference_context()` before the phase was known, so a CPU-only
   `silent_training` job failed closed with `inference_telemetry_stale` whenever the
   host GPU observation was older than 30 s. This produced the original job failure.
2. **Process (this incident).** The diagnostic used a write-capable workflow entry
   point against a live database and assumed `db.rollback()` covered it. It did not.

## 7. Detection method

The contamination was detected by re-reading the narration row after the probe and
comparing it with the job row, which still showed `failed`. The discrepancy
(`stage=awaiting_procedure_review` on a `failed` job) exposed the write. Reported
immediately; no repair attempted.

## 8. Containment decision

Owner selected **Option C**: preserve all affected records, do not delete, overwrite,
repair, approve, retry, or otherwise modify them. The narration is to be treated as
contaminated evidence until independent provenance is established, and excluded from
development acceptance evidence.

## 9. Quarantine — enforcement gap

**The application has no quarantine, invalidation, or exclusion mechanism.** A search of
`app/` for `quarantine|invalidate|contaminated|excluded_from|disputed` returns nothing,
and no such column or workflow state exists.

Therefore containment is currently **documentary only**, not enforced. The specific
risks that remain, because the narration sits at `awaiting_procedure_review`:

- The UI will render a **"Review procedure evidence"** panel for this narration, offering
  an **"Approve reviewed procedure"** action.
- Approving it would advance to training-draft generation and final rendering.
- `listNarrations` / the project review queue will display it as pending reviewer action.

Proposed smallest fail-closed safeguard for separate review (not implemented here,
because it requires a schema/state change the owner has not authorized):

1. Add a `quarantined_at` / `quarantine_reason` pair to `narrations` (migration `0012`),
   and
2. reject `POST …/procedure-review`, `…/approval`, `…/retry`, `…/training-draft`, and
   render submission with `409 narration_quarantined` whenever `quarantined_at` is set,
   hiding it from the reviewer queue.

Until that is authorized, the operational control is: **do not open narration
`c597c93a-6e01-46b3-b30f-15351b482bd5` in the UI, and do not approve or retry it.**

## 10. Downstream acceptance evidence

- **Affected:** any claim that narration `c597c93a…` demonstrates successful procedure
  extraction, OCR, or end-to-end narration. It must not be cited as such.
- **Not affected:** the original job-level evidence (`3c6cbe2a…` = `failed`,
  `inference_telemetry_stale`) remains valid, as does the telemetry-staleness
  diagnosis, which rested on read-only inspection.
- The corrected implementation is validated independently at `09dbb15` through isolated
  tests only — no production database was involved after the incident.

## 11. Required follow-up

1. Owner decision on whether to implement the quarantine safeguard (migration + guards).
2. Future agents: treat `c597c93a-6e01-46b3-b30f-15351b482bd5` and revisions 1–2 as
   contaminated; never approve, retry, or cite them.
3. Corrected real-video test must use a **new** narration on the same media, never a
   retry of this one.
4. If the contaminated rows are ever repaired, that requires explicit owner
   authorization and must be recorded in this document.

## 12. Confirmed facts vs unverified assumptions

**Confirmed by direct read-only inspection:** all state transitions, counts, and
absences listed in sections 2, 4 and 5; the absence of any quarantine mechanism in
source.

**Assumption (not independently proven):** that no other process wrote during the same
window. The audit trail shows no other actor, but absence of audit rows is not proof of
absence of writes by a process that bypasses audit.

## Evidence location

Raw, row-level capture (hashes, exact JSON, container state) is retained outside the
repository under the secured operational evidence directory, which is not committed
because it contains restricted operational data:

```
incident-INC-2026-11-26-narration-probe-write.json
  bytes  18621
  sha256 248c10b91acb8316431a0e4dca5201a8230f7e3055dc40c80fa5197a527e79f3
```

Captured read-only (`SELECT` / `json_build_object`); no writes were performed during
capture. An earlier incomplete capture (`65c83c2b…08f3`, all-null payload, caused by
querying a nonexistent `narrations.updated_at` column) was removed and recorded as
`.SUPERSEDED.json` beside it.
