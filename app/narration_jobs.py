"""Narration stages on the existing durable job/outbox and artifact model."""

import hashlib
import json
import os
import re
import tempfile
import uuid
from contextlib import nullcontext
from pathlib import Path

import httpx
from sqlalchemy import select, update

from . import narration as media
from . import speech_providers
from .adapters import get_training_text_adapter, training_text_status
from .agents import AgentUnavailableError
from .core import (
    ARTIFACT_ROOT,
    Audit,
    MediaAsset,
    Narration,
    NarrationRevision,
    ProjectMembership,
    User,
    WorkflowArtifact,
)
from .inference_coordination import (
    InferenceCoordinationError,
    heavy_inference_lease,
)
from .private_storage import private_file, write_private_file
from .training import (
    approved_procedure_revision,
    build_training_provenance,
    draft_digest,
    draft_matches_script,
    draft_script,
    training_markdown,
    validate_procedure,
    validate_script_evidence,
    validate_training_draft,
    validate_training_observations,
    validate_training_provenance,
)


def _validate_generation_stage_provenance(
    stages: list[dict], provider: dict, step_count: int
) -> None:
    if (not isinstance(stages, list) or not stages
            or any(not isinstance(item, dict) for item in stages)
            or not isinstance(provider, dict)
            or not isinstance(provider.get("model"), str)
            or not provider["model"]
            or not isinstance(provider.get("model_digest"), str)
            or len(provider["model_digest"]) != 64
            or any(char not in "0123456789abcdef" for char in provider["model_digest"])):
        raise ValueError("training_generation_stage_provenance_invalid")
    provider_name = provider.get("provider", "ollama")
    if provider_name == "ollama":
        expected = ["outline"]
        remaining = step_count
        while remaining > 0:
            batch_size = min(4, remaining)
            expected.append("procedure")
            expected.extend(["narration"] * batch_size)
            remaining -= batch_size
        expected.append("activities")
        route = "/api/chat"
        engine_fields: dict[str, object] = {"thinking_requested": False}
        version_key = "ollama_version"
    elif provider_name == "llama_cpp":
        # llama.cpp generates one per-step stage (procedure + narration together) and
        # has no thinking control, so it reports its own fixed route and stage list.
        expected = ["outline", "procedure", "activities"]
        route = "/v1/chat/completions"
        engine_fields = {"serving_engine": "llama.cpp"}
        version_key = "llama_cpp_version"
    else:
        raise ValueError("training_generation_stage_provenance_invalid")
    if [item.get("stage") for item in stages] != expected:
        raise ValueError("training_generation_stages_incomplete")

    for item in stages:
        if (
            item.get("schema_version") != 1
            or item.get("model_identifier") != provider.get("model")
            or item.get("model_digest") != provider.get("model_digest")
            or (provider.get("endpoint_sha256")
                and item.get("endpoint_sha256") != provider["endpoint_sha256"])
            or item.get("api_route") != route
            or not isinstance(item.get(version_key), str)
            or not item[version_key]
            or item.get("schema_validation_result") != "passed"
            or item.get("evidence_validation_result") != "passed"
            or any(item.get(key) != value for key, value in engine_fields.items())
        ):
            raise ValueError("training_generation_stage_provenance_invalid")



# Phases whose work is genuinely a heavy-inference / model transition. These keep
# the signed-telemetry admission gate and the shared Redis lease.
HEAVY_INFERENCE_PHASES = frozenset({"training_draft", "voice_preview"})


# Phases that run non-model media work (FFmpeg frame extraction, remote Docling OCR,
# speech synthesis). Whether they need admission depends on the job's options, so
# it is decided per job by `requires_heavy_inference_admission`.
CPU_MODEL_PHASES = frozenset({"analysis", "synthesize", "render"})


def requires_heavy_inference_admission(phase, options) -> bool:
    """Classify whether this narration job mutates GPU/model admission.

    Fails closed: an unknown phase, or an options blob that is not a mapping, is
    treated as admission-controlled. The classification is derived from the
    *persisted* job options, never from request JSON sent by a client, and it can
    never exempt a call that actually reaches a model -- ASR is opted in by phase
    and workflow here, and vision keeps its own per-frame guard at the inference
    boundary (`narration.py`).
    """
    if phase in HEAVY_INFERENCE_PHASES:
        return True
    if phase not in CPU_MODEL_PHASES:
        return True
    if not isinstance(options, dict):
        return True
    # Vision is heavy Ollama inference and is additionally lease-gated per frame.
    if options.get("vision") is not False:
        return True
    # Speech transcription loads a local CPU Whisper model for a spoken source.
    if phase == "analysis" and options.get("workflow") != "silent_training":
        return True
    return False


def heavy_inference_context(purpose, check, *, wait_seconds=30, ttl_seconds=300):
    """Authoritative admission boundary for OJU heavy inference/model transitions."""
    return heavy_inference_lease(
        purpose, check, wait_seconds=wait_seconds, ttl_seconds=ttl_seconds
    )


def stage(db, row, name, check):
    check()
    row.stage = name
    row.error = None
    db.add(Audit(job_id=row.job_id, actor="worker", action=f"narration:{name}"))
    db.commit()


def register(db, row, job, filename, content, media_type):
    artifact_id = str(uuid.uuid4())
    key = f"{job.id}/{artifact_id}/{filename}"
    write_private_file(ARTIFACT_ROOT, key, content)
    path = private_file(ARTIFACT_ROOT, key)
    db.add(WorkflowArtifact(
        id=artifact_id, job_id=job.id, project_id=row.project_id, owner=job.owner,
        relative_path=key, filename=filename, media_type=media_type,
        sha256=media.digest(path), size_bytes=path.stat().st_size,
    ))
    return artifact_id, key


def execute(db, job, check):
    row = db.get(Narration, job.spec["narration_id"])
    if not row or row.job_id != job.id or row.project_id != job.project_id:
        raise media.NarrationError("narration_job_identity_mismatch")
    asset = db.get(MediaAsset, row.media_id)
    if not asset or asset.project_id != row.project_id:
        raise media.NarrationError("source_media_unavailable")
    source = private_file(ARTIFACT_ROOT, asset.storage_key)
    if (source.stat().st_size != asset.size_bytes or asset.sha256 != row.source_sha256
            or media.digest(source) != row.source_sha256):
        raise media.NarrationError("source_media_integrity_changed")
    options = media.NarrationOptions.model_validate(row.options)
    if asset.size_bytes > 512 * 1024 * 1024:
        raise media.NarrationError("source_size_limit")
    # Admission is acquired here, at the phase that actually consumes the resource,
    # rather than unconditionally around every narration job. CPU-only silent
    # training (frame extraction + remote Docling OCR) therefore does not fail on
    # unrelated GPU telemetry, while every model-touching path still takes the
    # signed-telemetry gate and the shared Redis lease.
    admission = (
        heavy_inference_context(
            f"narration:{job.spec.get('phase', 'unknown')}",
            check,
            wait_seconds=5,
            ttl_seconds=3900,
        )
        if requires_heavy_inference_admission(job.spec.get("phase"), options.model_dump())
        else nullcontext()
    )
    with admission, tempfile.TemporaryDirectory(prefix="narration-") as work:
        directory = Path(work)
        metadata = media.probe(source, check)
        if not any(item["codec_type"] == "video" for item in metadata["streams"]):
            raise media.NarrationError("source_video_required")
        if job.spec["phase"] == "voice_preview":
            stage(db, row, "synthesizing_audio", check)
            revision = db.scalar(select(NarrationRevision).where(
                NarrationRevision.narration_id == row.id,
                NarrationRevision.revision == row.revision,
            ))
            sample_text = _preview_text(revision.script if revision else [])
            sample = [{"id": "sample", "start_ms": 0, "end_ms": 30000,
                       "text": sample_text}]
            audio = media.synthesize(sample, directory, options, 30, check,
                                     require_coverage=False)
            register(db, row, job, "voice-preview.wav", audio.read_bytes(), "audio/wav")
            # Preview provenance is a sidecar artifact: the approved narration's
            # analysis and provenance.json are never touched by a preview.
            register(db, row, job, "voice-preview.json",
                     json.dumps(_preview_provenance(options, sample_text, audio),
                                sort_keys=True).encode(), "application/json")
            row.stage = job.spec["return_stage"]
            db.commit()
            return None
        if job.spec["phase"] == "analysis":
            stage(db, row, "transcribing", check)
            transcript = (
                media.transcribe(source, directory, metadata, check)
                if options.workflow != "silent_training" and options.analysis_mode == "transcript"
                else {"status": "manual_not_transcribed", "segments": [], "language": None}
            )
            stage(db, row, "analyzing_scenes", check)
            scene_error = None
            try:
                observations = media.scenes(source, directory, metadata, options, check)
            except InferenceCoordinationError as exc:
                raise media.NarrationError(str(exc)) from exc
            except (media.NarrationError, httpx.HTTPError, json.JSONDecodeError) as exc:
                observations = []
                scene_error = (
                    (str(exc) or "optional_visual_analysis_failed")
                    if isinstance(exc, media.NarrationError)
                    else "visual_provider_request_or_response_failed"
                )
                db.add(Audit(job_id=job.id, actor="worker",
                             action="narration:optional_scene_analysis_unavailable"))
            provider_error = any(
                item.get("ocr_status") == "unavailable"
                or item.get("vision_status") == "unavailable"
                for item in observations
            )
            if provider_error:
                db.add(Audit(job_id=job.id, actor="worker",
                             action="narration:optional_scene_provider_unavailable"))
            stage(db, row, "drafting_script", check)
            row.analysis = {
                "media": metadata, "transcript": transcript, "scenes": observations,
                "scene_analysis": {
                    "status": (
                        "unavailable" if scene_error
                        else "partial" if provider_error
                        else "complete"
                    ),
                    "error": scene_error or (
                        "one_or_more_optional_providers_failed" if provider_error else None
                    ),
                },
                "ocr": (
                    "unavailable_optional_scene_analysis" if scene_error
                    else "partial" if any(item.get("ocr_status") == "unavailable" for item in observations)
                    else "complete" if options.ocr
                    else "unavailable_not_requested"
                ),
                "vision": (
                    "unavailable_optional_scene_analysis" if scene_error
                    else "partial_local_model_observations_require_review"
                    if options.vision and any(item.get("vision_status") == "unavailable" for item in observations)
                    else "local_model_observations_require_review" if options.vision
                    else "unavailable_not_requested"
                ),
                "style": options.style, "instructions": options.instructions,
                "language": options.language,
            }
            row.revision += 1
            row.approved_revision = None
            if options.workflow == "silent_training":
                if not observations:
                    raise media.NarrationError("training_scene_evidence_unavailable")
                for frame in observations:
                    check()
                    frame_id = frame["id"]
                    if not frame_id.startswith("frame-") or not frame_id[6:].isdigit():
                        raise media.NarrationError("training_scene_identity_invalid")
                    frame_path = directory / f"{frame_id}.jpg"
                    if (frame_path.is_symlink() or not frame_path.is_file()
                            or frame_path.stat().st_size > media.OCR_MAX_IMAGE_BYTES
                            or media.digest(frame_path) != frame.get("frame_sha256")):
                        raise media.NarrationError("training_scene_integrity_invalid")
                    artifact_id, _ = register(
                        db, row, job, f"{frame_id}.jpg", frame_path.read_bytes(), "image/jpeg",
                    )
                    frame["artifact_id"] = artifact_id
                duration = round(float(metadata["format"]["duration"]) * 1000)
                steps = [
                    {
                        "id": f"step-{index + 1}",
                        "start_ms": frame["timestamp_ms"],
                        "end_ms": observations[index + 1]["timestamp_ms"]
                        if index + 1 < len(observations) else duration,
                        "description": "",
                        "evidence": [frame["id"]],
                        "uncertainty": ["click", "keyboard", "intent", "visual"],
                        "decision": "pending",
                    }
                    for index, frame in enumerate(observations)
                ]
                row.analysis = {
                    **row.analysis,
                    "procedure": {
                        "contract_version": 1,
                        "evidence_version": row.revision,
                        "status": "pending",
                        "review_history": [],
                        "steps": validate_procedure(
                            steps, {frame["id"] for frame in observations}, duration
                        ),
                    },
                }
                script = []
            else:
                script = media.draft(row.analysis, options)
            db.add(NarrationRevision(
                id=str(uuid.uuid4()), narration_id=row.id, revision=row.revision,
                editor_id=job.owner_principal_id, script=script,
            ))
            register(db, row, job, "analysis.json",
                     json.dumps(row.analysis, ensure_ascii=False).encode(), "application/json")
            text = "\n".join(item["text"] for item in transcript["segments"])
            register(db, row, job, "transcript.txt", text.encode(), "text/plain")
            for fmt, kind in (("srt", "application/x-subrip"), ("vtt", "text/vtt")):
                register(db, row, job, f"transcript.{fmt}", media.subtitles(transcript["segments"], fmt), kind)
            row.stage = (
                "awaiting_procedure_review" if options.workflow == "silent_training"
                else "awaiting_script_approval"
            )
            db.commit()
            return None

        if job.spec["phase"] == "training_draft":
            procedure = row.analysis.get("procedure", {})
            approver = db.get(User, procedure.get("approved_by"))
            role = db.scalar(select(ProjectMembership.role).where(
                ProjectMembership.project_id == row.project_id,
                ProjectMembership.user_id == procedure.get("approved_by"),
            ))
            if (options.workflow != "silent_training" or procedure.get("status") != "approved"
                    or not approver or approver.disabled or role not in {"owner", "editor", "reviewer"}
                    or job.spec["revision"] != row.revision):
                raise media.NarrationError("approved_procedure_required")
            duration = round(float(metadata["format"]["duration"]) * 1000)
            steps = validate_procedure(
                procedure["steps"], {frame["id"] for frame in row.analysis["scenes"]},
                duration, approved=True,
            )
            accepted = [item for item in steps if item["decision"] == "accepted"]
            allowed = {evidence for item in accepted for evidence in item["evidence"]}
            try:
                approved_revision = approved_procedure_revision(procedure)
                validate_training_observations(
                    accepted,
                    [frame for frame in row.analysis["scenes"] if frame["id"] in allowed],
                    duration,
                )
            except ValueError as exc:
                raise media.NarrationError("approved_training_evidence_invalid") from exc
            evidence = {
                "contract_version": 1, "source_sha256": row.source_sha256,
                "duration_ms": duration, "approved_steps": accepted,
                "frames": [
                    {"id": frame["id"], "timestamp_ms": frame["timestamp_ms"],
                     "ocr": (frame.get("ocr") or "")[:512]}
                    for frame in row.analysis["scenes"] if frame["id"] in allowed
                ],
                "request": job.spec["training"],
            }
            stage(db, row, "drafting_script", check)
            try:
                adapter = get_training_text_adapter()
                source_revision = row.revision
                source_sha256 = row.source_sha256
                procedure_identity = draft_digest({
                    "evidence_version": procedure["evidence_version"],
                    "approved_procedure_revision": approved_revision,
                    "approved_steps": accepted,
                })
                try:
                    generation = adapter.generate_training(evidence, check)
                except InferenceCoordinationError as exc:
                    raise media.NarrationError(str(exc)) from exc
                draft = validate_training_draft(
                    generation.draft.model_dump(), allowed, duration, accepted
                )
                script = media.validate_script(draft_script(draft), duration)
                validate_script_evidence(script, accepted)
                provider = adapter.provenance()
                _validate_generation_stage_provenance(
                    generation.stages, provider, len(accepted)
                )
                provenance = build_training_provenance(
                    draft,
                    generation.stages,
                    provider,
                    evidence["frames"],
                    source_sha256,
                    source_revision,
                    approved_revision,
                )
                check()
                db.refresh(row)
                current_procedure = row.analysis.get("procedure", {})
                current_steps = [
                    item for item in current_procedure.get("steps", [])
                    if item.get("decision") == "accepted"
                ]
                current_identity = draft_digest({
                    "evidence_version": current_procedure.get("evidence_version"),
                    "approved_procedure_revision": (
                        approved_procedure_revision(current_procedure)
                        if current_procedure.get("status") == "approved" else None
                    ),
                    "approved_steps": current_steps,
                })
                if (row.revision != source_revision or row.source_sha256 != source_sha256
                        or current_identity != procedure_identity):
                    raise media.NarrationError("training_generation_source_stale")
            except AgentUnavailableError as exc:
                if exc.diagnostics:
                    db.refresh(row)
                    if (row.revision == job.spec["revision"]
                            and row.source_sha256 == evidence["source_sha256"]):
                        row.analysis = {
                            **row.analysis,
                            "training_generation_diagnostics": {
                                "schema_version": 1, "stages": exc.diagnostics,
                            },
                        }
                        db.commit()
                raise media.NarrationError(str(exc)) from exc
            except ValueError as exc:
                raise media.NarrationError("invalid_training_model_output") from exc
            except KeyError as exc:
                raise media.NarrationError("training_generation_source_stale") from exc
            new_analysis = {
                **row.analysis,
                "training_generation_diagnostics": None,
                "training_module": {
                    "contract_version": 2,
                    "schema_version": 1,
                    "draft": draft.model_dump(),
                    "provider": provider,
                    "provenance": provenance,
                },
            }
            new_analysis.pop("training_generation_diagnostics", None)
            result = db.execute(update(Narration).where(
                Narration.id == row.id,
                Narration.revision == source_revision,
                Narration.source_sha256 == source_sha256,
            ).values(
                analysis=new_analysis,
                revision=source_revision + 1,
                approved_revision=None,
                stage="awaiting_script_approval",
                error=None,
            ).execution_options(synchronize_session=False))
            if result.rowcount != 1:
                db.rollback()
                raise media.NarrationError("training_generation_source_stale")
            db.refresh(row)
            db.add(NarrationRevision(
                id=str(uuid.uuid4()), narration_id=row.id, revision=row.revision,
                editor_id=job.owner_principal_id, script=script,
            ))
            db.commit()
            return None

        revision = db.scalar(select(NarrationRevision).where(
            NarrationRevision.narration_id == row.id,
            NarrationRevision.revision == row.revision,
        ))
        approver = db.get(User, revision.approved_by) if revision and revision.approved_by else None
        role = db.scalar(select(ProjectMembership.role).where(
            ProjectMembership.project_id == row.project_id,
            ProjectMembership.user_id == revision.approved_by if revision else False,
        ))
        if (row.approved_revision != row.revision or not revision or not approver
                or approver.disabled
                or role not in ({"owner", "editor", "reviewer"} if options.workflow == "silent_training"
                                else {"owner", "editor"})
                or job.spec["revision"] != row.revision):
            raise media.NarrationError("approved_script_revision_required")
        script = media.validate_script(revision.script, round(float(metadata["format"]["duration"]) * 1000))
        if options.workflow == "silent_training":
            procedure = row.analysis.get("procedure", {})
            procedure_approver = db.get(User, procedure.get("approved_by"))
            procedure_role = db.scalar(select(ProjectMembership.role).where(
                ProjectMembership.project_id == row.project_id,
                ProjectMembership.user_id == procedure.get("approved_by"),
            ))
            if (procedure.get("status") != "approved" or not procedure_approver
                    or procedure_approver.disabled
                    or procedure_role not in {"owner", "editor", "reviewer"}):
                raise media.NarrationError("approved_procedure_required")
            steps = validate_procedure(
                procedure["steps"], {frame["id"] for frame in row.analysis["scenes"]},
                round(float(metadata["format"]["duration"]) * 1000), approved=True,
            )
            try:
                validate_script_evidence(script, steps)
                module = row.analysis.get("training_module")
                if not module:
                    raise ValueError("training_draft_required")
                allowed = {ref for step in steps if step["decision"] == "accepted" for ref in step["evidence"]}
                draft = validate_training_draft(
                    module["draft"], allowed, round(float(metadata["format"]["duration"]) * 1000), steps,
                )
                if (module.get("approved_sha256") != draft_digest(draft.model_dump())
                        or not draft_matches_script(draft, script)):
                    raise ValueError("training_draft_approval_changed")
                if module.get("contract_version") == 2:
                    validate_training_provenance(
                        module["provenance"],
                        draft,
                        module["provider"],
                        row.analysis["scenes"],
                        row.source_sha256,
                        approved_procedure_revision(procedure),
                        require_human_approved=True,
                    )
            except ValueError as exc:
                raise media.NarrationError("training_approval_or_evidence_invalid") from exc
        audio = None
        if options.audio_mode != "preserve":
            stage(db, row, "synthesizing_audio", check)
            audio = media.synthesize(script, directory, options, float(metadata["format"]["duration"]), check)
        stage(db, row, "mixing_audio", check)
        output = directory / "video.mp4"
        if options.render_annotations and options.workflow != "silent_training":
            raise media.NarrationError("reviewed_training_annotations_required")
        annotations = [item.model_dump() for item in draft.annotations] if options.render_annotations else None
        result = media.mux(source, audio, output, metadata, options, check, annotations)
        stage(db, row, "verifying_artifact", check)
        if output.stat().st_size > 256 * 1024 * 1024 or media.digest(source) != row.source_sha256:
            raise media.NarrationError("derived_quota_or_source_integrity_failure")
        provenance = {
            "schema_version": 1, "operation": "narrate_existing_video",
            "project_id": row.project_id, "job_id": job.id, "source_media_id": row.media_id,
            "source_sha256": row.source_sha256, "script_revision": row.revision,
            "script_sha256": hashlib.sha256(
                json.dumps(script, sort_keys=True).encode()).hexdigest(),
            "approved_by": revision.approved_by, "options": options.model_dump(),
            "transcription": row.analysis["transcript"].get("provider", "not_run"),
            "tts": _narration_tts_provenance(options, audio, check),
            "ffmpeg_version": media.run(["ffmpeg", "-version"], check).decode().splitlines()[0],
            "ffprobe": result, "source_media": metadata,
            "visual_stream_sha256": media.video_hash(output, check),
            "visual_transform": "reviewed_annotations" if options.render_annotations else "none",
            "render_profile": options.render_profile,
            "render_codec": next(
                (s for s in result.get("streams", [])
                 if s.get("codec_type") == "video"),
                {},
            ).get("codec_name", "unknown"),
            "output_sha256": media.digest(output), "output_bytes": output.stat().st_size,
        }
        video_id, video_key = register(db, row, job, "video.mp4", output.read_bytes(), "video/mp4")
        if options.workflow == "silent_training":
            register(db, row, job, "procedure.json",
                     json.dumps(row.analysis["procedure"], ensure_ascii=False).encode(), "application/json")
            register(db, row, job, "teaching-script.json",
                     json.dumps(script, ensure_ascii=False).encode(), "application/json")
            manifest = {
                "contract_version": 1, "project_id": row.project_id,
                "source_media_id": row.media_id, "source_sha256": row.source_sha256,
                "procedure": procedure, "frames": row.analysis["scenes"],
                "script_revision": row.revision, "script_approved_by": revision.approved_by,
                "script_approved_at": revision.approved_at.isoformat() if revision.approved_at else None,
                "training_draft_sha256": module["approved_sha256"], "provider": module["provider"],
            }
            register(db, row, job, "evidence-manifest.json",
                     json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode(), "application/json")
            register(db, row, job, "training-module.json",
                     json.dumps(draft.model_dump(), ensure_ascii=False, sort_keys=True).encode(),
                     "application/json")
            register(db, row, job, "training-module.md", training_markdown(draft), "text/markdown")
            register(db, row, job, "chapter-index.json",
                     json.dumps([item.model_dump() for item in draft.chapters],
                                ensure_ascii=False, sort_keys=True).encode(), "application/json")
            for filename, sections in (
                ("lab-guide.md", ("Prerequisites", "Learning objectives", "Lab steps",
                                  "Validation checkpoints", "Troubleshooting")),
                ("learner-handout.md", ("Prerequisites", "Learning objectives", "Chapters",
                                        "Lab steps", "Validation checkpoints", "Assessment")),
                ("assessment.md", ("Assessment",)),
                ("answer-key.md", ("Answer explanations",)),
            ):
                register(db, row, job, filename, training_markdown(draft, sections), "text/markdown")
        if audio:
            register(db, row, job, "narration.wav", audio.read_bytes(), "audio/wav")
        # Cues follow the speech that was actually synthesized: a silent segment
        # gets no cue, and a cue never extends past the end of its own audio.
        subtitled = _subtitled_script(script)
        for fmt, kind in (("srt", "application/x-subrip"), ("vtt", "text/vtt")):
            register(db, row, job, f"narration.{fmt}", media.subtitles(subtitled, fmt), kind)
        register(db, row, job, "provenance.json", json.dumps(provenance, sort_keys=True).encode(), "application/json")
        row.stage = "awaiting_review"
        db.commit()
        return video_id, video_key, provenance["output_sha256"]


def capabilities():
    model = Path(os.environ.get("NARRATION_ASR_MODEL", "/models/asr/faster-whisper-tiny"))
    vision_url = os.environ.get("NARRATION_VISION_URL") or os.environ.get("AGENT_URL") or ""
    vision_model = os.environ.get("NARRATION_VISION_MODEL") or os.environ.get("AGENT_MODEL") or ""
    vision_digest = os.environ.get("NARRATION_VISION_MODEL_DIGEST") or os.environ.get("AGENT_MODEL_DIGEST") or ""
    speech = speech_providers.catalog()
    return {
        "voices": media.VOICES, "speech_engine": speech.default_provider or "unavailable",
        "speech": {
            "default_provider": speech.default_provider,
            "default_voice": speech.default_voice,
            "providers": [
                {"id": item.id, "status": item.status, "reason": item.reason,
                 "kind": item.kind, "license": item.license}
                for item in speech.providers
            ],
        },
        "asr_requires_optional_worker_and_approved_model": True,
        "asr_model_present": (model / "model.bin").is_file(),
        "vision_configured": bool(
            vision_url
            and vision_model
            and re.fullmatch(r"[0-9a-f]{64}", vision_digest.strip().lower())
        ),
        "training_text": training_text_status(),
        "tts_available_in_this_process": any(
            item.status == "ready" for item in speech.providers
        ),
    }


PREVIEW_MAX_CHARS = 400
PREVIEW_FALLBACK_TEXT = (
    "This is a preview of the selected narration voice. "
    "Microsoft Entra ID app registrations are managed from the portal."
)


def _preview_text(script: list[dict]) -> str:
    """Use the approved wording for the preview so terminology is actually audible.

    Only the *first* spoken segment is sampled, truncated at a sentence boundary,
    and the full script is untouched: a preview never edits or reorders content.
    """
    spoken = [item["text"].strip() for item in script if item.get("text", "").strip()]
    if not spoken:
        return PREVIEW_FALLBACK_TEXT
    text = spoken[0]
    if len(text) <= PREVIEW_MAX_CHARS:
        return text
    clipped = text[:PREVIEW_MAX_CHARS]
    boundary = max(clipped.rfind(". "), clipped.rfind("? "), clipped.rfind("! "))
    return (clipped[:boundary + 1] if boundary > 80 else clipped).strip()


def _preview_provenance(options, sample_text: str, audio: Path) -> dict:
    measurements = media.synthesis_measurements()
    return {
        "schema_version": 1,
        "operation": "voice_preview",
        "sample_text_chars": len(sample_text),
        "sample_text_sha256": hashlib.sha256(sample_text.encode()).hexdigest(),
        "options": {
            "tts_provider": options.tts_provider, "tts_voice": options.tts_voice,
            "tts_model": options.tts_model, "tts_model_revision": options.tts_model_revision,
            "rate": options.rate, "tts_expressiveness": options.tts_expressiveness,
            "tts_pronunciation": options.tts_pronunciation,
        },
        "synthesis": measurements,
        "audio_sha256": media.digest(audio),
        "audio_bytes": audio.stat().st_size,
        "audio_duration_seconds": round(
            float(media.probe(audio, lambda: None)["format"]["duration"]), 3),
    }


def _subtitled_script(script: list[dict]) -> list[dict]:
    """Merge each segment's measured audio into the cue source.

    ``audio_ms`` comes from the synthesis pass, so ``subtitles`` can end a cue at
    the real end of speech and omit cues for segments that produced no audio.
    When the measurement is unavailable the script passes through unchanged.
    """
    measured = {item.get("segment_id"): item
                for item in media.synthesis_measurements().get("segments", [])
                if isinstance(item, dict)}
    if not measured:
        return script
    output = []
    for item in script:
        match = measured.get(item.get("id"))
        entry = dict(item)
        if match is not None:
            entry["audio_ms"] = match.get("audio_ms")
        output.append(entry)
    return output


def _narration_tts_provenance(options, audio, check) -> dict:
    """Record the engine that actually produced the audio, not the configured one."""
    if audio is None:
        return {"provider": "not_run_original_audio_preserved"}
    measurements = media.synthesis_measurements()
    catalog = speech_providers.catalog()
    definition = next((item for item in catalog.providers
                       if item.id == options.tts_provider), None)
    version = None
    if options.tts_provider == "espeak_ng":
        version = media.run(["espeak-ng", "--version"], check).decode().splitlines()[0]
    return {
        "provider": measurements.get("provider", options.tts_provider),
        "provider_label": definition.label if definition else None,
        "model": options.tts_model or (definition.model if definition else None),
        "model_revision": options.tts_model_revision or (
            definition.model_revision if definition else None),
        "voice": measurements.get("voice", options.tts_voice or options.voice),
        "license": definition.license if definition else None,
        "kind": definition.kind if definition else None,
        "version": version,
        "is_legacy_engine": (definition.id in speech_providers.LEGACY_PROVIDERS
                             if definition else None),
        "audio_duration_seconds": measurements.get("audio_duration_seconds"),
        "timeline_seconds": measurements.get("timeline_seconds"),
        "coverage": measurements.get("coverage"),
        "segment_audio_sha256": measurements.get("segment_audio_sha256", []),
        "segments": measurements.get("segments", []),
    }
