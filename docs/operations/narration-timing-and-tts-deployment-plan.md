# Narration timing + natural TTS — deployment plan (NOT AUTHORIZED YET)

Status: **prepared, not executed**. Requires separate owner authorization.
Source commit: `620b15abc50f27ea2379a7871efe9c52ea7abd27`.

This plan changes behaviour for _new_ renders only. It does not touch approved
artifacts, review history, project membership, or any existing row.

## 1. What changes

| Area                    | Change                                                                      | Risk                                                                        |
| ----------------------- | --------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| `app/narration.py`      | Measured coverage gate; subtitle cues follow speech                         | Medium — a render that previously "succeeded" with silence now fails closed |
| `app/narration_jobs.py` | Subtitles built from measured audio; coverage in provenance; preview bypass | Low                                                                         |
| `app/api.py`            | `intentional_silence` on narration settings; `timing` on narration result   | Low (additive)                                                              |
| `frontend/`             | Predicted vs measured timing panel                                          | Low                                                                         |
| concat list             | Relative paths (fixes neural multi-segment assembly)                        | Low — also affects espeak multi-segment                                     |

### Behavioural consequence to expect

Any narration whose approved script is much shorter than its video will now
**fail with `timing_revision_required; unintended_silence` instead of
producing a mostly-silent MP4**. This is the intended correction, but an
operator who re-runs an old long-window script will see a failure rather than a
file. Re-author the script/timing, or set `intentional_silence` deliberately.

## 2. Required services

Only two containers must be rebuilt/redeployed:

- `api` (narration result `timing`, settings field)
- `render-worker` (synthesis gate, subtitles, concat fix)
- `frontend` (timing panel)

`postgres`, `redis`, `dispatcher`, `nginx` and telemetry are **unchanged**: no
migration, no schema change, no queue-name change, no image for them.

## 3. Neural TTS is a separate, additional decision

The plan above ships the _timing_ fix and the _already-written_ neural TTS
integration. It does **not** provision a neural voice. As measured on the
running worker (`deployments/evidence-20261129/probe-speech-runtime.sh`):

- `espeak-ng`: present
- `kokoro` python package: **absent**
- `kokoro-v1_0.pth` weights: **absent**
- `torch` / `chatterbox`: **absent**

To enable Kokoro (the preferred local-first neural voice), the owner must
authorize all three of:

1. Adding `kokoro`, `misaki`, `soundfile`, `numpy` to the worker image.
2. An **offline model acquisition** step: `hexgrad/Kokoro-82M` weights placed in
   a mounted model directory, with a `provisioning.json` recording the revision.
3. Rebuilding the worker image and mounting that directory read-only.

Until then, `catalog()` reports `kokoro: tts_kokoro_runtime_missing` and no
default provider is offered — the UI will not pretend a neural voice exists.

Chatterbox additionally needs torch + CUDA and is not recommended for this host.
ElevenLabs stays disabled; enabling it egresses approved script text and spends
credits, which requires its own explicit consent + key.

## 4. Rollback

The change is a single commit with no schema or data migration, so rollback is
a revert plus a redeploy of the previous image digests:

```
git revert 620b15abc50f27ea2379a7871efe9c52ea7abd27
```

- No downgrade step is needed (no migration was applied).
- Artifacts produced under the new gate remain valid and readable by the old
  code (provenance gains a `tts.coverage` key; nothing is removed).
- Jobs that failed under the new gate stay `failed` with an explicit error and
  can be re-run after re-authoring the script.

## 5. Verification after deploy (read-only)

1. `GET /v1/narration/capabilities` — confirm the catalog reports the expected
   provider statuses for the deployed worker.
2. Create a **disposable** project with the 5 s baseline video and a script that
   deliberately under-covers: expect `timing_revision_required`, not a video.
3. Repeat with a script that fills the window: expect `complete` and an SRT
   whose last cue ends at the measured speech, not at the video end.
4. Confirm `job d61b1186` / artifact `cf8dcd4d` still hash to `7527f2c6…d90`.

## 6. Not in scope

Regenerating the 90 s Entra narration. The existing approved output stays as
the historical record of the defect; a corrected narration is a new job against
a re-authored script, and is a separate owner decision.
