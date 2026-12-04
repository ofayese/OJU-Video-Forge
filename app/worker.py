import hashlib
import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

from redis import Redis
from rq import Queue, Worker
from sqlalchemy import select, update

from . import narration_jobs
from .audio_workflows import (
    MAX_AUDIO_BYTES,
    WORKFLOW_VERSION,
    AudioWorkflowError,
    canonical_hash,
    checksum,
    manifest,
    serialize_subtitles,
    validate_audio,
    validate_captions,
)
from .comfyui import ComfyUIAdapter, WorkflowRegistry
from .config import get_settings
from .core import (
    ARTIFACT_ROOT,
    REDIS_URL,
    AudioAsset,
    Job,
    MediaAsset,
    Project,
    ProjectMembership,
    SessionLocal,
    User,
    WorkflowArtifact,
    recover_jobs,
    transition,
)
from .private_storage import private_file, write_private_file
from .rendering import RenderEngine
from .review import generated_checksum

WORKFLOW = Path("/workflows/wan22-t2v-api.json")
GPU_LOCK_NAME = "oju-video-forge:comfyui:generation"
GPU_LOCK_SECONDS = 7200
GPU_WAIT_SECONDS = 3000
GPU_INPUTS = {
    "positive_prompt", "negative_prompt", "seed", "width", "height", "frames", "fps",
}
WAN_MODEL_ID = "wan22-ti2v-5b"
WAN_MODEL_REVISION = "ee6f4a40737a995bf5818954cfce6d59443b0f04"
WAN_WORKFLOW_VERSION = "wan22-ti2v-5b@ea7faae6999fb31338f43408ff4a575bd3f7d9a0"
MAX_WORKFLOW_BYTES = 16 * 1024 * 1024
logger = logging.getLogger(__name__)



class ModelProviderUnavailableError(RuntimeError):
    pass


class JobCancelledError(Exception):
    pass


def _cancel_requested(job_id):
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        return job is None or job.status in ('cancel_requested', 'cancelled')


def _run_ffmpeg(job_id, args, timeout):
    process = subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + timeout
    try:
        while process.poll() is None:
            if _cancel_requested(job_id):
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                raise JobCancelledError()
            if time.monotonic() >= deadline:
                process.kill()
                process.wait()
                raise subprocess.TimeoutExpired(args, timeout)
            time.sleep(0.25)
        _, stderr = process.communicate()
        if process.returncode:
            raise subprocess.CalledProcessError(
                process.returncode, args, stderr=stderr
            )
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_generation_spec(spec):
    if not isinstance(spec, dict):
        raise ValueError("Invalid generation request")
    prompt = spec.get("prompt")
    if (type(prompt) is not str or not prompt.strip() or len(prompt) > 1000
            or any(not char.isprintable() and char not in "\n\t" for char in prompt)):
        raise ValueError("Invalid generation prompt")
    negative_prompt = spec.get("negative_prompt", "")
    if (type(negative_prompt) is not str or len(negative_prompt) > 1000
            or any(not char.isprintable() and char not in "\n\t" for char in negative_prompt)):
        raise ValueError("Invalid generation negative prompt")
    bounds = {
        "width": (256, 1280),
        "height": (144, 720),
        "frames": (17, 81),
        "fps": (8, 24),
        "seed": (0, 2**32 - 1),
    }
    values = {}
    for field, (lower, upper) in bounds.items():
        value = spec.get(field)
        if type(value) is not int or not lower <= value <= upper:
            raise ValueError("Invalid generation settings")
        values[field] = value
    if (values["width"] % 32 or values["height"] % 32
            or (values["frames"] - 1) % 4 or values["fps"] not in {8, 16, 24}):
        raise ValueError("Unsupported generation settings")
    return {
        "positive_prompt": prompt.strip(),
        "negative_prompt": negative_prompt.strip(),
        "seed": values["seed"],
        "width": values["width"],
        "height": values["height"],
        "frames": values["frames"],
        "fps": values["fps"],
    }


def _workflow_registration():
    if WORKFLOW.is_symlink() or not WORKFLOW.is_file():
        raise RuntimeError("Approved ComfyUI workflow is unavailable")
    if WORKFLOW.stat().st_size > MAX_WORKFLOW_BYTES:
        raise RuntimeError("Approved ComfyUI workflow exceeds the size limit")
    try:
        graph = json.loads(WORKFLOW.read_text(encoding="utf-8"))
        raw_mapping = json.loads(os.environ.get("WAN_NODE_MAPPING", "{}"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise RuntimeError("Approved ComfyUI workflow configuration is invalid") from exc
    if not isinstance(raw_mapping, dict) or set(raw_mapping) != GPU_INPUTS:
        raise RuntimeError("WAN_NODE_MAPPING must bind every supported generation input")
    registry = WorkflowRegistry()
    registry.register("wan22_t2v", graph, raw_mapping)
    return registry


def _verify_generated_mp4(output, spec):
    path = output.local_path
    if (path.suffix.lower() != ".mp4" or path.is_symlink() or not path.is_file()
            or not output.ffprobe_validated):
        raise RuntimeError("ComfyUI output is not a verified MP4")
    size = path.stat().st_size
    if not 0 < size <= 512 * 1024 * 1024 or size != output.size_bytes:
        raise RuntimeError("ComfyUI output size is invalid")
    if sha256(path) != output.sha256:
        raise RuntimeError("ComfyUI output checksum does not match")
    probe = output.media_probe
    if not isinstance(probe, dict):
        raise RuntimeError("ComfyUI output metadata is invalid")
    format_data = probe.get("format")
    streams = probe.get("streams")
    if not isinstance(format_data, dict) or not isinstance(streams, list):
        raise RuntimeError("ComfyUI output metadata is invalid")
    format_names = format_data.get("format_name")
    if not isinstance(format_names, str) or "mp4" not in format_names.split(","):
        raise RuntimeError("ComfyUI output is not an MP4 container")
    videos = [stream for stream in streams if isinstance(stream, dict)
              and stream.get("codec_type") == "video"]
    if len(videos) != 1:
        raise RuntimeError("ComfyUI output must contain one video stream")
    video = videos[0]
    if video.get("codec_name") not in {"h264", "hevc", "av1", "mpeg4"}:
        raise RuntimeError("ComfyUI output uses an unsupported video codec")
    if video.get("width") != spec["width"] or video.get("height") != spec["height"]:
        raise RuntimeError("ComfyUI output dimensions do not match the request")
    try:
        frame_rate = float(Fraction(video.get("avg_frame_rate")))
    except (TypeError, ValueError, ZeroDivisionError, OverflowError) as exc:
        raise RuntimeError("ComfyUI output frame rate is invalid") from exc
    if not math.isfinite(frame_rate) or abs(frame_rate - spec["fps"]) > 0.01:
        raise RuntimeError("ComfyUI output frame rate does not match the request")
    duration = format_data.get("duration")
    try:
        seconds = float(duration)
    except (TypeError, ValueError, OverflowError) as exc:
        raise RuntimeError("ComfyUI output duration is invalid") from exc
    expected = spec["frames"] / spec["fps"]
    tolerance = max(2 / spec["fps"], 0.1)
    if not math.isfinite(seconds) or not expected - tolerance <= seconds <= expected + tolerance:
        raise RuntimeError("ComfyUI output duration does not match the request")


def _validate_generation_project(db, job):
    if not job.project_id:
        raise ValueError("AI generation requires a project")
    project = db.get(Project, job.project_id)
    if job.owner_principal_kind == "user" and job.owner_principal_id:
        user = db.get(User, job.owner_principal_id)
        membership = db.scalar(select(ProjectMembership).where(
            ProjectMembership.project_id == job.project_id,
            ProjectMembership.user_id == job.owner_principal_id,
        ))
        authorized = (
            user is not None
            and not user.disabled
            and membership is not None
            and membership.role in {"owner", "editor"}
        )
    elif (
        job.owner_principal_kind == "service"
        and job.owner_principal_id == job.owner
    ):
        has_members = db.scalar(
            select(ProjectMembership.id).where(
                ProjectMembership.project_id == job.project_id
            )
        ) is not None
        authorized = project is not None and project.owner == job.owner and not has_members
    else:
        authorized = False
    if not project or not authorized:
        raise ValueError("AI generation project authorization no longer valid")


def _generate_wan22(job, output_dir, artifact_id=None, heartbeat=None):
    spec = _validate_generation_spec(job.spec)
    registry = _workflow_registration()
    work_dir = output_dir / ".comfyui"
    settings = get_settings()
    redis_client = Redis.from_url(REDIS_URL)
    lock = None
    outputs = []
    acquired = False
    destination = output_dir / "generated.mp4"
    provenance_path = output_dir / "provenance.json"
    try:
        work_dir.mkdir(mode=0o700)
        lock = redis_client.lock(
            GPU_LOCK_NAME, timeout=GPU_LOCK_SECONDS
        )
        # Acquire the GPU lock with periodic heartbeat ticks so a long admission
        # wait does not stall the job's liveness signal and trigger false stale
        # recovery. Each acquisition attempt is bounded to one second; the
        # heartbeat ticks between attempts while the total wait is bounded by
        # GPU_WAIT_SECONDS.
        deadline = time.monotonic() + GPU_WAIT_SECONDS
        acquired = False
        while time.monotonic() < deadline:
            if heartbeat is not None:
                heartbeat.tick()
            if _cancel_requested(job.id):
                raise JobCancelledError()
            remaining = deadline - time.monotonic()
            acquired = lock.acquire(blocking=True, blocking_timeout=min(1.0, remaining))
            if acquired:
                break
        if not acquired:
            if heartbeat is not None:
                heartbeat.tick()
            acquired = lock.acquire(blocking=False)
            if not acquired:
                raise RuntimeError("GPU generation capacity is busy")
        with ComfyUIAdapter(
            settings.comfyui_url,
            registry,
            work_dir,
            max_wait_seconds=GPU_WAIT_SECONDS,
            max_output_bytes=512 * 1024 * 1024,
            max_total_output_bytes=512 * 1024 * 1024,
            max_output_count=1,
        ) as adapter:
            submission = adapter.submit("wan22_t2v", spec)
            adapter.wait_for_completion(
                submission.prompt_id,
                timeout=GPU_WAIT_SECONDS,
                on_poll=heartbeat if heartbeat is not None else None,
            )
            outputs = adapter.retrieve_outputs(submission)
        if len(outputs) != 1:
            raise RuntimeError("ComfyUI must return exactly one video")
        output = outputs[0]
        _verify_generated_mp4(output, spec)
        output_provenance = output.provenance()
        output_provenance["local_filename"] = "generated.mp4"
        os.replace(output.local_path, destination)
        provenance = {
            "schema_version": 1,
            "job_id": job.id,
            "project_id": getattr(job, "project_id", None),
            "artifact_id": artifact_id,
            "operation": job.operation,
            "status": "verified",
            "model": {
                "id": WAN_MODEL_ID,
                "revision": WAN_MODEL_REVISION,
                "license": "Apache-2.0",
            },
            "workflow": {
                "version": WAN_WORKFLOW_VERSION,
                "source_commit": "ea7faae6999fb31338f43408ff4a575bd3f7d9a0",
                "sha256": output_provenance["workflow_sha256"],
            },
            "prompt_sha256": hashlib.sha256(spec["positive_prompt"].encode("utf-8")).hexdigest(),
            "negative_prompt_sha256": hashlib.sha256(
                spec["negative_prompt"].encode("utf-8")
            ).hexdigest(),
            "generation": {key: spec[key] for key in ("seed", "width", "height", "frames", "fps")},
            "output": output_provenance,
        }
        with provenance_path.open("x", encoding="utf-8") as destination_file:
            json.dump(provenance, destination_file, sort_keys=True, allow_nan=False)
            destination_file.write("\n")
        return f"{job.id}/generated.mp4"
    except Exception:
        destination.unlink(missing_ok=True)
        provenance_path.unlink(missing_ok=True)
        raise
    finally:
        for output in outputs:
            output.local_path.unlink(missing_ok=True)
        shutil.rmtree(work_dir, ignore_errors=True)
        try:
            if acquired and lock is not None:
                lock.release()
        finally:
            redis_client.close()



def _execute_audio_workflow(db, job):
    project = db.get(Project, job.project_id)
    if not project or project.owner != job.owner:
        raise AudioWorkflowError("Project ownership could not be verified")
    spec = job.spec
    if type(spec.get("workflow_version")) is not int or spec["workflow_version"] != WORKFLOW_VERSION:
        raise AudioWorkflowError("Unsupported audio workflow version")
    step = spec.get("step")
    asset = None
    audio_data = None
    if spec.get("audio_asset_id"):
        asset = db.get(AudioAsset, spec["audio_asset_id"])
        if (not asset or asset.project_id != project.id or asset.owner != job.owner):
            raise AudioWorkflowError("Audio asset ownership could not be verified")
        if asset.size_bytes > MAX_AUDIO_BYTES:
            raise AudioWorkflowError("Audio asset exceeds the supported size")
        source = private_file(ARTIFACT_ROOT, asset.relative_path)
        audio_data = source.read_bytes()
        if (len(audio_data) != asset.size_bytes
                or checksum(audio_data) != asset.sha256):
            raise AudioWorkflowError("Audio asset integrity check failed")
        audio_metadata = validate_audio(audio_data)
        if audio_metadata["duration_ms"] != asset.duration_ms:
            raise AudioWorkflowError("Audio asset metadata changed")

    if step == "narration":
        text = spec.get("text")
        language = spec.get("language")
        if (type(text) is not str or not text.strip() or len(text) > 2000
                or type(language) is not str
                or not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", language)):
            raise AudioWorkflowError("Narration request is invalid")
        raise ModelProviderUnavailableError
    if step == "transcription":
        if asset is None:
            raise AudioWorkflowError("Transcription requires a project audio asset")
        raise ModelProviderUnavailableError
    if step != "captions":
        raise AudioWorkflowError("Unsupported audio workflow step")

    cues = validate_captions(spec.get("captions"))
    if asset and any(cue["end_ms"] > asset.duration_ms for cue in cues):
        raise AudioWorkflowError("Caption timing exceeds the source audio duration")
    formats = spec.get("formats")
    if (type(formats) is not list or not formats or len(formats) > 2
            or len(set(formats)) != len(formats)
            or any(value not in ("srt", "vtt") for value in formats)):
        raise AudioWorkflowError("Subtitle formats are invalid")
    outputs = {f"captions.{fmt}": serialize_subtitles(cues, fmt) for fmt in formats}
    input_manifest = []
    if asset:
        input_manifest.append({
            "asset_id": asset.id,
            "sha256": asset.sha256,
            "size_bytes": asset.size_bytes,
        })
    if "captions" in spec:
        input_manifest.append({
            "kind": "caption_cues",
            "sha256": canonical_hash(cues),
        })
    if type(spec.get("text")) is str:
        input_manifest.append({
            "kind": "narration_text",
            "sha256": hashlib.sha256(spec["text"].encode("utf-8")).hexdigest(),
        })

    artifact_ids = {name: str(uuid.uuid4()) for name in outputs}
    manifest_data = manifest(
        project_id=project.id,
        job_id=job.id,
        inputs=input_manifest,
        outputs=outputs,
        output_ids=artifact_ids,
        step=step,
    )
    manifest_id = str(uuid.uuid4())
    artifact_data = {
        **outputs,
        "manifest.json": manifest_data,
    }
    artifact_records = []
    for filename, data in artifact_data.items():
        artifact_id = manifest_id if filename == "manifest.json" else artifact_ids[filename]
        relative_path = (
            f"projects/{project.id}/artifacts/{job.id}/{filename}"
        )
        write_private_file(ARTIFACT_ROOT, relative_path, data)
        artifact_records.append(WorkflowArtifact(
            id=artifact_id,
            job_id=job.id,
            project_id=project.id,
            owner=job.owner,
            relative_path=relative_path,
            filename=filename,
            media_type=("application/json" if filename == "manifest.json"
                        else "text/vtt" if filename.endswith(".vtt")
                        else "application/x-subrip"),
            sha256=checksum(data),
            size_bytes=len(data),
        ))
    db.add_all(artifact_records)
    transition(db, job, "awaiting_review", "worker", artifact=manifest_id)


def _cleanup_render_output(inputs, result):
    try:
        path = Path(result.path)
        workspace = path.parent
        if (path.name != 'output.mp4' or not workspace.name.startswith('render-')
                or workspace.is_symlink()
                or workspace.parent.resolve(strict=True) != inputs.resolve(strict=True)):
            return
        path.unlink(missing_ok=True)
        workspace.rmdir()
    except (AttributeError, OSError, RuntimeError, TypeError):
        pass


def _finish_or_cancel(
    db,
    job,
    status,
    artifact=None,
    artifact_id=None,
    artifact_sha256=None,
):
    if not transition(
        db,
        job,
        status,
        'worker',
        artifact=artifact,
        artifact_id=artifact_id,
        artifact_sha256=artifact_sha256,
    ):
        if job.status == 'cancel_requested':
            transition(db, job, 'cancelled', 'worker')


def _stage_timeline_inputs(db, job):
    project = db.get(Project, job.project_id)
    user = db.scalar(select(User).where(User.username == job.owner))
    membership = db.scalar(select(ProjectMembership).where(
        ProjectMembership.project_id == job.project_id,
        ProjectMembership.user_id == user.id if user else False,
    ))
    if not project or not user or user.disabled or not membership or membership.role not in {"owner", "editor"}:
        raise ValueError("Render project authorization no longer valid")
    inputs = ARTIFACT_ROOT / job.id / "inputs"
    if inputs.exists() or inputs.is_symlink():
        raise ValueError("Job staging already exists")
    manifest = job.spec["input_manifest"]
    if (not isinstance(manifest, list) or not 1 <= len(manifest) <= 17
            or sum(item["size_bytes"] for item in manifest) > 512 * 1024 * 1024
            or shutil.disk_usage(ARTIFACT_ROOT).free < 768 * 1024 * 1024):
        raise ValueError("Render input or disk quota exceeded")
    for item in manifest:
        asset = db.get(MediaAsset, item["id"])
        if (not asset or asset.project_id != job.project_id
                or asset.sha256 != item["sha256"] or asset.size_bytes != item["size_bytes"]
                or asset.storage_key != item["storage_key"]
                or item["path"] != f"{asset.id}{Path(asset.storage_key).suffix.lower()}"):
            raise ValueError("Render input identity changed")
        source = private_file(ARTIFACT_ROOT, asset.storage_key)
        if source.stat().st_size != asset.size_bytes or sha256(source) != asset.sha256:
            raise ValueError("Render input integrity check failed")
        write_private_file(ARTIFACT_ROOT, f"{job.id}/inputs/{item['path']}", source.read_bytes())
        if sha256(private_file(ARTIFACT_ROOT, f"{job.id}/inputs/{item['path']}")) != asset.sha256:
            raise ValueError("Input changed while staging")
    if "title" in job.spec["timeline"] or job.spec["timeline"].get("captions"):
        font = Path("/usr/share/fonts/dejavu/DejaVuSans.ttf")
        write_private_file(ARTIFACT_ROOT, f"{job.id}/inputs/font.ttf", font.read_bytes())


HEARTBEAT_INTERVAL_SECONDS = 5


class _JobHeartbeat:
    """Liveness signal for one execution attempt of a running job.

    ``recover_stale_jobs()`` treats a ``running`` job as abandoned purely from the
    age of ``updated_at``. Only the timeline render harness used to refresh that
    column, so a healthy GPU (``wan22_t2v``) or narration (``narrate_existing_video``)
    job that legitimately outlived ``STALE_WORKER_SECONDS`` was failed as
    ``worker_lost`` while still working.

    This object refreshes ``updated_at`` at most every ``HEARTBEAT_INTERVAL_SECONDS``
    (bounded write load) and only while the database still records this job as
    ``running``. It is an in-band checkpoint, not a background thread: every
    long-running path already calls a ``check()`` hook, which doubles as the tick.

    Ownership fencing: the ``UPDATE`` is conditioned on ``status == 'running'`` AND on
    the ``review_version`` snapshotted when this heartbeat was constructed. Status
    alone is not enough: ``recover_jobs()`` resets the SAME row to
    ``dispatch_pending`` and re-enqueues it, so a row can return to ``running``
    while the displaced original attempt is still alive. Without the attempt token,
    that stale attempt would keep refreshing a newer attempt's ``updated_at`` and
    hide the newer attempt's real death from ``recover_stale_jobs()``.

    ``review_version`` is the row's optimistic-concurrency token (``version_id_col``)
    and every ``transition()``/``Job`` UPDATE advances it, so it distinguishes
    consecutive executions of one job row without a schema change. Once recovery,
    a cancel, or a newer attempt moves the row on, a late heartbeat matches zero
    rows and cannot revive or re-own the job.

    This is database job liveness only - it does not touch the Redis inference
    lease contract, and it does not interrupt an in-flight model request.
    """

    __slots__ = ("job_id", "_interval", "_last", "_attempt_version")

    def __init__(self, job_id: str, interval: float = HEARTBEAT_INTERVAL_SECONDS) -> None:
        self.job_id = job_id
        self._interval = interval
        self._last = 0.0
        self._attempt_version = self._current_attempt_version()

    def _current_attempt_version(self) -> int | None:
        """Snapshot the execution token; ``None`` disables the heartbeat safely.

        Called from the worker after its own ``running`` transition, so the row is
        already owned by this attempt. A read failure must not fail the job: the
        heartbeat then stays off and the existing stale-recovery timeout applies.
        """
        try:
            with SessionLocal() as heartbeat_db:
                return heartbeat_db.scalar(
                    select(Job.review_version).where(Job.id == self.job_id)
                )
        except Exception as exc:  # noqa: BLE001 - heartbeat must never fail the job
            logger.warning(
                "heartbeat disabled for job %s (%s)", self.job_id, type(exc).__name__
            )
            return None

    def tick(self) -> None:
        now = time.monotonic()
        if now - self._last < self._interval:
            return
        if self._attempt_version is None:
            return
        try:
            with SessionLocal() as heartbeat_db:
                heartbeat_db.execute(
                    update(Job)
                    .where(
                        Job.id == self.job_id,
                        Job.status == "running",
                        Job.review_version == self._attempt_version,
                    )
                    .values(updated_at=datetime.now(UTC))
                    .execution_options(synchronize_session=False)
                )
                heartbeat_db.commit()
        except Exception as exc:  # noqa: BLE001 - heartbeat must never fail the job
            # Visible but non-fatal: a transient database error must not turn a
            # healthy render into a failure. Losing the signal only risks the
            # existing stale-recovery timeout, which is reported, not hidden.
            logger.warning("heartbeat unavailable for job %s (%s)", self.job_id, type(exc).__name__)
        self._last = now


def execute(job_id: str):
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if not job or job.status not in ('queued', 'dispatch_pending', 'cancel_requested'):
            return
        if job.status == 'cancel_requested':
            transition(db, job, 'cancelled', 'worker')
            return
        while not transition(db, job, 'running', 'worker'):
            if job.status not in ('queued', 'dispatch_pending'):
                return
        result = None
        provenance_path = None
        provenance_created = False
        inputs = None
        try:
            if _cancel_requested(job_id):
                raise JobCancelledError()
            if job.operation == 'render_timeline_v1':
                if str(uuid.UUID(job.id)) != job.id:
                    raise ValueError('Invalid job identity')
                root = ARTIFACT_ROOT.resolve(strict=True)
                if "input_manifest" in job.spec:
                    _stage_timeline_inputs(db, job)
                output_dir = root / job.id
                inputs = output_dir / 'inputs'
                if (output_dir.is_symlink() or inputs.is_symlink()
                        or not inputs.resolve(strict=True).is_relative_to(root / job.id)):
                    raise ValueError('Invalid staged input directory')
                heartbeat = _JobHeartbeat(job_id)

                def check_cancel():
                    heartbeat.tick()
                    return _cancel_requested(job_id)

                engine = RenderEngine(inputs, font='font.ttf' if (inputs / 'font.ttf').exists() else None,
                                      cancel=check_cancel)
                result = engine.render(json.dumps(job.spec['timeline'], ensure_ascii=False,
                                                  separators=(',', ':')))
                provenance_path = output_dir / 'provenance.json'
                fd = os.open(provenance_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                provenance_created = True
                with os.fdopen(fd, 'w', encoding='utf-8') as file:
                    json.dump(result.provenance, file, sort_keys=True, indent=2)
                artifact_id = str(uuid.uuid4())
                artifact_key = str(result.path.relative_to(root))
                output_checksum = result.provenance["output_sha256"]
                if job.project_id:
                    db.add(WorkflowArtifact(
                        id=artifact_id, job_id=job.id, project_id=job.project_id,
                        owner=job.owner, relative_path=artifact_key, filename="video.mp4",
                        media_type="video/mp4", sha256=output_checksum,
                        size_bytes=result.path.stat().st_size,
                    ))
                _finish_or_cancel(
                    db, job, 'awaiting_review',
                    artifact=artifact_key, artifact_id=artifact_id,
                    artifact_sha256=output_checksum,
                )
                if job.status == 'cancelled':
                    _cleanup_render_output(inputs, result)
                    if provenance_created:
                        try:
                            provenance_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                return
            if job.operation == "audio_workflow":
                _execute_audio_workflow(db, job)
            elif job.operation == "narrate_existing_video":
                _validate_generation_project(db, job)

                # Narration runs a local model request per stage and can outlive the
                # stale-worker threshold; tick the heartbeat from the same hook that
                # enforces cancellation.
                heartbeat = _JobHeartbeat(job.id)

                def check_narration():
                    heartbeat.tick()
                    if _cancel_requested(job.id):
                        raise JobCancelledError()

                try:
                    result = narration_jobs.execute(db, job, check_narration)
                except narration_jobs.InferenceCoordinationError as exc:
                    reason = str(exc)
                    if "lease_unavailable" in reason:
                        raise narration_jobs.media.NarrationError(
                            "narration_capacity_busy; retry later"
                        ) from exc
                    raise narration_jobs.media.NarrationError(reason) from exc
                if result:
                    artifact_id, artifact, output_hash = result
                    _finish_or_cancel(db, job, "awaiting_review", artifact=artifact,
                                      artifact_id=artifact_id, artifact_sha256=output_hash)
                else:
                    _finish_or_cancel(db, job, "awaiting_review")
            elif job.operation == 'render_test':
                if Path(job.id).name != job.id or job.id in {'.', '..'}:
                    raise ValueError('Invalid artifact identifier')
                artifact_root = ARTIFACT_ROOT.resolve()
                output_dir = artifact_root / job.id
                if output_dir.is_symlink() or output_dir.resolve().parent != artifact_root:
                    raise ValueError('Invalid artifact directory')
                output_dir.mkdir(mode=0o750, parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(
                    prefix='.work-', dir=output_dir
                ) as work_dir:
                    temp_dest = Path(work_dir) / 'test.mp4'
                    _run_ffmpeg(job.id, [
                        'ffmpeg', '-nostdin', '-y', '-f', 'lavfi', '-i',
                        'testsrc2=size=640x360:rate=24', '-t', '5',
                        '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        '-movflags', '+faststart', str(temp_dest),
                    ], timeout=120)
                    artifact = f'{job.id}/test.mp4'
                    os.replace(temp_dest, output_dir / 'test.mp4')
                    output_checksum = generated_checksum(job, artifact=artifact)
                    checksum_path = Path(work_dir) / 'SHA256SUMS'
                    checksum_path.write_text(f'{output_checksum}  test.mp4\n')
                    os.replace(checksum_path, output_dir / 'SHA256SUMS')
                _finish_or_cancel(
                    db,
                    job,
                    'awaiting_review',
                    artifact=artifact,
                    artifact_id=str(uuid.uuid4()),
                    artifact_sha256=output_checksum,
                )
            elif job.operation == 'wan22_t2v':
                if _cancel_requested(job_id):
                    raise JobCancelledError()
                if not get_settings().comfyui_enabled:
                    raise RuntimeError("ComfyUI generation is disabled")
                _validate_generation_project(db, job)
                # GPU generation blocks on the ComfyUI queue/prompt for minutes and
                # emits no database writes of its own; tick before the long call.
                heartbeat = _JobHeartbeat(job_id)
                heartbeat.tick()
                output_dir = ARTIFACT_ROOT / job.id
                output_dir.mkdir(mode=0o750, parents=True, exist_ok=False)
                artifact_id = str(uuid.uuid4())

                def poll_with_cancel():
                    heartbeat.tick()
                    if _cancel_requested(job_id):
                        raise JobCancelledError()

                artifact = _generate_wan22(
                    job, output_dir, artifact_id, heartbeat=poll_with_cancel
                )
                artifact_path = private_file(ARTIFACT_ROOT, artifact)
                artifact_sha256 = sha256(artifact_path)
                db.add(WorkflowArtifact(
                    id=artifact_id,
                    job_id=job.id,
                    project_id=job.project_id,
                    owner=job.owner,
                    relative_path=artifact,
                    filename="video.mp4",
                    media_type="video/mp4",
                    sha256=artifact_sha256,
                    size_bytes=artifact_path.stat().st_size,
                ))
                _finish_or_cancel(
                    db,
                    job,
                    'awaiting_review',
                    artifact=artifact,
                    artifact_sha256=artifact_sha256,
                )
            else:
                raise RuntimeError("Unsupported operation")
        except JobCancelledError:
            if job.operation == "narrate_existing_video":
                row = db.get(narration_jobs.Narration, job.spec["narration_id"])
                if row:
                    row.stage = "cancelled"
                    db.commit()
            db.refresh(job)
            if job.status == 'running':
                transition(db, job, 'cancel_requested', 'worker')
            if job.status == 'cancel_requested':
                transition(db, job, 'cancelled', 'worker')
        except Exception as exc:
            db.rollback()
            db.refresh(job)
            if job.operation == "narrate_existing_video":
                row = db.get(narration_jobs.Narration, job.spec["narration_id"])
                if row:
                    row.stage = "failed"
                    row.error = str(exc)[:500] if isinstance(exc, narration_jobs.media.NarrationError) else "narration_failed; inspect private worker diagnostics"
                    db.commit()
            if job.operation == 'render_timeline_v1':
                if result is not None and inputs is not None:
                    _cleanup_render_output(inputs, result)
                if provenance_created:
                    try:
                        provenance_path.unlink(missing_ok=True)
                    except OSError:
                        pass
            if job.status == 'cancel_requested':
                transition(db, job, 'cancelled', 'worker')
                return
            if job.operation == "audio_workflow":
                if isinstance(exc, ModelProviderUnavailableError):
                    error = "provider_unavailable; NOT_VERIFIED"
                elif isinstance(exc, AudioWorkflowError):
                    error = f"invalid_audio_workflow: {str(exc)[:200]}"
                else:
                    error = "audio_workflow_failed"
            elif job.operation == "wan22_t2v":
                error = "ComfyUI generation failed; inspect restricted worker diagnostics."
            elif job.operation == 'render_timeline_v1':
                error = f'{type(exc).__name__}: timeline render failed'
            else:
                error = "Job execution failed; details withheld"
            try:
                transitioned = transition(db, job, 'failed', 'worker', error=error)
            except Exception:
                if job.operation == 'render_timeline_v1':
                    raise
                raise RuntimeError("job execution failed") from None
            if not transitioned:
                if job.status == 'cancel_requested':
                    transition(db, job, 'cancelled', 'worker')
                    return
            if job.operation in {"render_test", "wan22_t2v"} or error == "Job execution failed; details withheld":
                raise RuntimeError("job execution failed") from None
            raise
        finally:
            if (job.operation == "render_timeline_v1" and "input_manifest" in job.spec
                    and job.status in {"awaiting_review", "failed", "cancelled"}):
                for item in job.spec["input_manifest"]:
                    try:
                        private_file(ARTIFACT_ROOT, f"{job.id}/inputs/{item['path']}").unlink()
                    except (OSError, ValueError):
                        logger.warning("Staged input cleanup unavailable for job %s", job.id)
                font = ARTIFACT_ROOT / job.id / "inputs" / "font.ttf"
                try:
                    if font.is_file() and not font.is_symlink():
                        font.unlink()
                except OSError:
                    logger.warning("Staged font cleanup unavailable for job %s", job.id)


def main():
    connection = Redis.from_url(REDIS_URL)
    job_queue = Queue("video", connection=connection, default_timeout=3600)
    with SessionLocal() as db:
        recover_jobs(db, job_queue)
    Worker([job_queue], connection=connection).work()


if __name__ == "__main__":
    main()
