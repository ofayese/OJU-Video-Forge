"""Project deliverables: eligibility, authorized streaming, and ZIP packages.

This module is the *delivery* view over the artifacts that already exist. It
adds no second registry: every file it serves is resolved through
``WorkflowArtifact`` (and, for legacy uploads, ``MediaArtifact``), authorized
against project membership, and integrity-checked against the SHA-256 recorded
at registration time.

Two distinct access levels exist and are never conflated:

* ``approved_delivery`` - a human approved this exact artifact. This is what a
  deliverables listing advertises and what a package may contain.
* ``review_access`` - the job is still awaiting review and the caller is an
  owner/reviewer of the project. Reviewing media is legitimate, but it is not a
  finished product and must never be presented as one.

Provider independence: nothing here names a speech engine. Audio is recognized
by its registered media type and provenance is passed through verbatim, so a
Kokoro, Chatterbox, ElevenLabs, or eSpeak narration all deliver identically.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterable, Literal

from .core import ARTIFACT_ROOT, Job, MediaAsset, Narration, WorkflowArtifact
from .private_storage import private_file

# Delivery states. These describe *delivery readiness*, not workflow state; the
# underlying job status remains the single source of truth for the workflow.
DELIVERY_PROCESSING = "processing"
DELIVERY_FAILED = "failed"
DELIVERY_AWAITING_REVIEW = "awaiting_review"
DELIVERY_APPROVED = "approved"
DELIVERY_REJECTED = "rejected"
DELIVERY_MISSING = "missing_artifact"

PROCESSING_STATUSES = frozenset({
    "dispatch_pending", "queued", "running", "cancel_requested", "submitted_to_comfyui",
})

DELIVERABLE_OPERATIONS = frozenset({
    "narrate_existing_video", "render_timeline_v1", "render_test", "wan22_t2v",
})

# Roles that may see media which is not yet approved (reviewing is not delivery).
REVIEW_ACCESS_ROLES = frozenset({"owner", "editor", "reviewer"})

PREVIEW_MEDIA_TYPES = frozenset({"video/mp4", "video/quicktime", "video/webm"})
CAPTION_MEDIA_TYPES = frozenset({"application/x-subrip", "text/vtt", "text/plain"})

# INC-2026-11-26: a diagnostic probe wrote synthetic narration artifacts into a
# real project. That narration must never be offered as a deliverable. The
# exclusion is fail-closed: the id is denied by default, and any additional id
# comes from explicit configuration, so removing configuration cannot expose it.
QUARANTINED_NARRATIONS: frozenset[str] = frozenset({
    "c597c93a-6e01-46b3-b30f-15351b482bd5",
})
QUARANTINE_ENV = "DELIVERY_QUARANTINE_NARRATIONS"

# Package layout. ``manifest.json`` is generated; the rest are copied byte-for-
# byte from registered artifacts.
PACKAGE_FOLDER = "OJU-Video-Forge-Deliverable"
PACKAGE_PREFERRED_ORDER = (
    "video.mp4", "narration.wav", "narration.srt", "narration.vtt", "provenance.json",
)
# Files that are working copies rather than products (analysis, transcripts,
# per-frame evidence) are required for the manifest's integrity record but are
# not the delivery package itself.
PACKAGE_EXCLUDED_FILENAMES = frozenset({
    "analysis.json", "transcript.txt", "transcript.srt", "transcript.vtt",
    "manifest.json", "captions.srt", "captions.vtt",
})
PACKAGE_TEXT_TYPES = frozenset({
    "application/json", "text/vtt", "application/x-subrip", "text/plain", "text/markdown",
})
MAX_PACKAGE_BYTES = 512 * 1024 * 1024
MAX_PROVENANCE_BYTES = 256 * 1024
CHUNK = 1024 * 1024

# Media access tickets. A native ``<video src>`` element cannot send an
# Authorization header, and the session bearer must never be placed in a URL.
# The API therefore mints a short-lived, artifact-scoped, HMAC-signed ticket
# that the preview routes accept as ``?ticket=``. The ticket names exactly one
# project/job/artifact and expires in minutes; it grants no other authority.
MEDIA_TICKET_TTL = timedelta(minutes=10)
MEDIA_TICKET_MAX_TTL = 600
MEDIA_TICKET_PREFIX = "m1"


class DeliveryError(Exception):
    """Structured delivery failure; ``code`` is stable and safe to display."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ArtifactRef:
    """A resolved, project-bound artifact with its integrity facts."""

    id: str
    job_id: str
    project_id: str
    filename: str
    media_type: str
    size_bytes: int
    sha256: str
    path: Path

    def safe_name(self) -> str:
        return safe_filename(self.filename)


def safe_filename(value: str, fallback: str = "artifact") -> str:
    """A filename that is safe in a Content-Disposition header and a ZIP entry."""
    name = os.path.basename(str(value).replace("\\", "/")).strip()
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).lstrip(".")
    if not name or name in {".", ".."}:
        return fallback
    return name[:120]


def quarantine_ids(extra: str | None = None) -> frozenset[str]:
    """Return the enforced exclusion set, never shrinking below the default."""
    ids = set(QUARANTINED_NARRATIONS)
    if extra is None:
        extra = os.environ.get(QUARANTINE_ENV, "")
    for value in str(extra).split(","):
        candidate = value.strip()
        if candidate:
            ids.add(candidate)
    return frozenset(ids)


def narration_for_job(db, job: Job) -> Narration | None:
    narration_id = (job.spec or {}).get("narration_id")
    if not narration_id:
        return None
    return db.get(Narration, narration_id)


def is_quarantined(db, job: Job) -> bool:
    narration = narration_for_job(db, job)
    if narration is None:
        return False
    return narration.id in quarantine_ids()


def delivery_state(db, job: Job, artifacts: list[WorkflowArtifact]) -> str:
    """Map the workflow state onto delivery readiness without inventing states."""
    if job.status in PROCESSING_STATUSES:
        return DELIVERY_PROCESSING
    if job.status == "failed" or job.status == "cancelled":
        return DELIVERY_FAILED
    if job.status == "rejected":
        return DELIVERY_REJECTED
    if job.status == "awaiting_review":
        return DELIVERY_AWAITING_REVIEW
    if job.status == "approved":
        if not artifacts:
            return DELIVERY_MISSING
        primary = job.artifact_id
        if primary and not any(item.id == primary for item in artifacts):
            return DELIVERY_MISSING
        return DELIVERY_APPROVED
    return DELIVERY_FAILED


def delivery_ready(db, job: Job, artifacts: list[WorkflowArtifact]) -> bool:
    """True only for a human-approved artifact that may be handed out as final."""
    if is_quarantined(db, job):
        return False
    return delivery_state(db, job, artifacts) == DELIVERY_APPROVED


def review_accessible(db, job: Job, artifacts: list[WorkflowArtifact]) -> bool:
    """True when a reviewer may legitimately inspect not-yet-approved media."""
    if is_quarantined(db, job):
        return False
    state = delivery_state(db, job, artifacts)
    return state in {DELIVERY_AWAITING_REVIEW, DELIVERY_APPROVED}


def artifacts_for_job(db, job: Job) -> list[WorkflowArtifact]:
    return list(db.query(WorkflowArtifact).filter(
        WorkflowArtifact.job_id == job.id,
        WorkflowArtifact.project_id == job.project_id,
    ).order_by(WorkflowArtifact.created_at, WorkflowArtifact.id).all())


def resolve_artifact(db, project_id: str, job_id: str, artifact_id: str,
                     root: Path = ARTIFACT_ROOT) -> tuple[Job, ArtifactRef]:
    """Resolve one artifact, proving it belongs to this project *and* this job.

    A forged pairing (artifact id from another project, or an artifact id that
    exists but belongs to a different job) is reported as not found: the caller
    must not learn whether the id exists elsewhere.
    """
    job = db.get(Job, job_id)
    if job is None or job.project_id != project_id:
        raise DeliveryError("deliverable_not_found")
    row = db.get(WorkflowArtifact, artifact_id)
    if row is None:
        raise DeliveryError("deliverable_not_found")
    if row.project_id != project_id or row.job_id != job_id:
        raise DeliveryError("deliverable_not_found")
    try:
        path = private_file(root, row.relative_path)
    except (FileNotFoundError, ValueError) as exc:
        raise DeliveryError("deliverable_missing") from exc
    if path.stat().st_size != row.size_bytes:
        raise DeliveryError("deliverable_integrity_failed")
    return job, ArtifactRef(
        id=row.id, job_id=row.job_id, project_id=row.project_id, filename=row.filename,
        media_type=row.media_type, size_bytes=row.size_bytes, sha256=row.sha256, path=path,
    )


def verify_digest(ref: ArtifactRef) -> None:
    """Stream the file and compare it to the registered digest (bounded memory)."""
    digest = hashlib.sha256()
    total = 0
    with ref.path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
            total += len(chunk)
    if total != ref.size_bytes or digest.hexdigest() != ref.sha256:
        raise DeliveryError("deliverable_integrity_failed")


def iter_bytes(path: Path, start: int, length: int) -> Iterable[bytes]:
    """Yield ``length`` bytes from ``start`` without buffering the whole file."""
    remaining = length
    with path.open("rb") as handle:
        handle.seek(start)
        while remaining > 0:
            chunk = handle.read(min(CHUNK, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Resolve a single ``bytes=`` range, or raise for an unsatisfiable one.

    Multi-range requests are deliberately unsupported (``None`` -> full body):
    browsers only need single ranges for seeking, and honouring several would
    require a multipart body that is easy to get wrong.
    """
    if not header:
        return None
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not match:
        return None
    start_text, end_text = match.groups()
    if not start_text and not end_text:
        return None
    if not start_text:
        suffix = int(end_text)
        if suffix <= 0 or size <= 0:
            raise DeliveryError("range_unsatisfiable")
        start = max(0, size - suffix)
        return start, size - 1
    start = int(start_text)
    end = int(end_text) if end_text else size - 1
    if size <= 0 or start >= size or start > end:
        raise DeliveryError("range_unsatisfiable")
    return start, min(end, size - 1)


def content_disposition(filename: str) -> str:
    """RFC 6266 attachment header with an ASCII-only fallback name."""
    name = safe_filename(filename)
    ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "artifact"
    return f'attachment; filename="{ascii_name}"'


def inline_disposition(filename: str) -> str:
    name = safe_filename(filename)
    ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "artifact"
    return f'inline; filename="{ascii_name}"'


# ---------------------------------------------------------------------------
# Media access tickets
# ---------------------------------------------------------------------------


def _ticket_key(root: Path | str | None = None) -> bytes:
    """The signing key, derived deterministically when no explicit key is set.

    Two containers must agree, so the derivation input is the artifact root
    (identical for the API and any other consumer) plus the database identity -
    never a random per-process value. An explicit ``DELIVERY_TICKET_KEY`` takes
    precedence and is the recommended production setting.

    ``root`` is resolved at call time (not as a default argument) so a caller
    that rebinds the artifact root - a test, or a differently mounted worker -
    signs and verifies with the same key it is actually using.
    """
    explicit = os.environ.get("DELIVERY_TICKET_KEY", "")
    if explicit:
        return hashlib.sha256(f"explicit:{explicit}".encode()).digest()
    from .core import DATABASE_URL

    effective = ARTIFACT_ROOT if root is None else root
    seed = f"oju-delivery-ticket:v1:{DATABASE_URL}:{effective}"
    return hashlib.sha256(seed.encode()).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _sign(payload: str, key: bytes) -> str:
    return _b64(hmac.new(key, payload.encode("ascii"), hashlib.sha256).digest())


def issue_media_ticket(*, project_id: str, job_id: str, artifact_id: str,
                       session_id: str | None, ttl_seconds: int = 600,
                       root: Path | str | None = None) -> dict:
    """Mint a short-lived ticket authorizing playback of exactly one artifact."""
    ttl = max(30, min(int(ttl_seconds), MEDIA_TICKET_MAX_TTL))
    expires = int((datetime.now(UTC) + timedelta(seconds=ttl)).timestamp())
    body = {
        "v": MEDIA_TICKET_PREFIX,
        "p": project_id,
        "j": job_id,
        "a": artifact_id,
        "s": session_id or "",
        "e": expires,
        "n": secrets.token_hex(8),
    }
    payload = _b64(json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return {
        "ticket": f"{payload}.{_sign(payload, _ticket_key(root))}",
        "expires_at": datetime.fromtimestamp(expires, UTC).isoformat(),
        "expires_in": ttl,
    }


@dataclass(frozen=True)
class TicketClaims:
    project_id: str
    job_id: str
    artifact_id: str
    session_id: str


def decode_media_ticket(ticket: str | None, *, root: Path | str | None = None) -> TicketClaims:
    """Verify the signature and expiry of a ticket, without binding it to a URL."""
    if not ticket or not isinstance(ticket, str) or ticket.count(".") != 1:
        raise DeliveryError("media_ticket_invalid")
    payload, signature = ticket.split(".", 1)
    try:
        expected = _sign(payload, _ticket_key(root))
        if not hmac.compare_digest(signature, expected):
            raise DeliveryError("media_ticket_invalid")
        body = json.loads(_unb64(payload))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise DeliveryError("media_ticket_invalid") from exc
    if not isinstance(body, dict) or body.get("v") != MEDIA_TICKET_PREFIX:
        raise DeliveryError("media_ticket_invalid")
    if not isinstance(body.get("e"), int) or body["e"] < int(datetime.now(UTC).timestamp()):
        raise DeliveryError("media_ticket_expired")
    if not all(isinstance(body.get(key), str) for key in ("p", "j", "a", "s")):
        raise DeliveryError("media_ticket_invalid")
    return TicketClaims(project_id=body["p"], job_id=body["j"],
                        artifact_id=body["a"], session_id=body["s"])


def verify_media_ticket(ticket: str | None, *, project_id: str, job_id: str,
                        artifact_id: str,
                        root: Path | str | None = None) -> TicketClaims:
    """Validate signature, expiry and the exact artifact binding of a ticket."""
    claims = decode_media_ticket(ticket, root=root)
    if (claims.project_id, claims.job_id, claims.artifact_id) != (
            project_id, job_id, artifact_id):
        # A ticket is bound to one artifact. Any other target is a forgery.
        raise DeliveryError("media_ticket_mismatch")
    return claims


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------


def provenance_for_job(artifacts: Iterable[WorkflowArtifact],
                       root: Path = ARTIFACT_ROOT) -> dict | None:
    """Read a job's ``provenance.json`` (bounded) so listings can show the engine."""
    for item in artifacts:
        if item.filename != "provenance.json" or item.size_bytes > MAX_PROVENANCE_BYTES:
            continue
        try:
            path = private_file(root, item.relative_path)
            if path.stat().st_size != item.size_bytes:
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError, OSError):
            return None
        return data if isinstance(data, dict) else None
    return None


def _narration_provenance(db, job: Job) -> Narration | None:
    return narration_for_job(db, job)


def _narration_facts(narration: Narration | None, tts: dict | None = None) -> dict | None:
    """Engine/voice facts come from the authoritative record, never a constant.

    ``tts`` is the generation block written into the job's provenance. Its
    measured ``audio_duration_seconds`` is what lets a listing say whether the
    synthesized speech actually spans the video, instead of assuming it does.
    """
    if narration is None:
        return None
    options = narration.options or {}
    tts = tts or {}
    provider = options.get("tts_provider") or (
        "espeak_ng" if options.get("voice") else None
    )
    return {
        "provider": provider or tts.get("provider"),
        "voice": options.get("tts_voice") or options.get("voice") or tts.get("voice"),
        "model": options.get("tts_model") or None,
        "model_revision": options.get("tts_model_revision") or None,
        "render_profile": options.get("render_profile"),
        "stage": narration.stage,
        "revision": narration.revision,
        "approved_revision": narration.approved_revision,
        "audio_duration_seconds": tts.get("audio_duration_seconds"),
        "timeline_seconds": tts.get("timeline_seconds"),
        "is_legacy_engine": tts.get("is_legacy_engine"),
    }


def describe_job(db, job: Job, root: Path = ARTIFACT_ROOT) -> dict:
    """One deliverables row. Contains no host path and no artifact volume."""
    artifacts = artifacts_for_job(db, job)
    state = delivery_state(db, job, artifacts)
    provenance = provenance_for_job(artifacts, root)
    narration = _narration_provenance(db, job)
    source = db.get(MediaAsset, job.media_id) if job.media_id else None
    video = next((item for item in artifacts if item.media_type in PREVIEW_MEDIA_TYPES), None)
    ready = delivery_ready(db, job, artifacts)
    reviewable = review_accessible(db, job, artifacts)
    product = deliverable_product(job, artifacts, narration, (provenance or {}).get("tts"))
    return {
        "job_id": job.id,
        "project_id": job.project_id,
        "operation": job.operation,
        "product_name": _product_name(job, source, artifacts),
        "output_type": "video" if video else ("audio" if any(
            item.media_type.startswith("audio/") for item in artifacts) else "other"),
        **product,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
        "source_media": None if source is None else {
            "id": source.id, "filename": source.filename, "sha256": source.sha256,
            "size_bytes": source.size_bytes,
        },
        "narration_id": narration.id if narration else None,
        "narration": _narration_facts(narration, (provenance or {}).get("tts")),
        "render_profile": ((narration.options or {}).get("render_profile")
                           if narration else None) or (provenance or {}).get("render_profile"),
        "workflow_status": job.status,
        "delivery_state": state,
        "delivery_ready": ready,
        "review_accessible": reviewable,
        "quarantined": is_quarantined(db, job),
        "review_version": job.review_version,
        "review": _review_summary(db, job),
        "provenance": None if not provenance else {
            "tts": provenance.get("tts"),
            "render_profile": provenance.get("render_profile"),
            "render_codec": provenance.get("render_codec"),
            "output_sha256": provenance.get("output_sha256"),
            "script_revision": provenance.get("script_revision"),
        },
        "artifacts": [
            _artifact_summary(item, job, ready, reviewable)
            for item in artifacts
        ],
        "media": _media_facts(video, root),
    }


def _review_summary(db, job: Job) -> dict | None:
    """The latest human decision on this exact job version, if any."""
    from .core import Review

    row = db.query(Review).filter(Review.job_id == job.id).order_by(
        Review.version.desc()).first()
    if row is None:
        return None
    return {
        "decision": row.decision,
        "actor": row.actor,
        "at": row.at.isoformat() if getattr(row, "at", None) else None,
        "version": row.version,
        "artifact_id": row.artifact_id,
        "artifact_sha256": row.artifact_sha256,
    }


def _artifact_summary(item: WorkflowArtifact, job: Job, ready: bool,
                      reviewable: bool) -> dict:
    previewable = ready or reviewable
    return {
        "id": item.id,
        "filename": item.filename,
        "media_type": item.media_type,
        "size_bytes": item.size_bytes,
        "sha256": item.sha256,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "is_primary": item.id == job.artifact_id,
        "kind": artifact_kind(item.filename, item.media_type),
        "downloadable": previewable,
        "previewable": previewable and item.media_type in PREVIEW_MEDIA_TYPES,
    }


def artifact_kind(filename: str, media_type: str) -> str:
    name = filename.casefold()
    if media_type in PREVIEW_MEDIA_TYPES:
        return "video"
    if media_type.startswith("audio/"):
        return "audio"
    if media_type in CAPTION_MEDIA_TYPES or name.endswith((".srt", ".vtt")):
        return "subtitles"
    if name == "provenance.json" or media_type == "application/json":
        return "provenance"
    return "other"


def _has_narration_track(artifacts: list[WorkflowArtifact], narration: Narration | None) -> bool:
    """Whether the product is meant to carry narration audio.

    Read from evidence, never assumed: a written narration record plus a
    registered audio waveform. A silent timeline render has neither and must
    not be described as narrated.
    """
    if narration is None:
        return False
    return any(item.media_type.startswith("audio/") for item in artifacts)


def deliverable_product(job: Job, artifacts: list[WorkflowArtifact],
                        narration: Narration | None,
                        tts: dict | None) -> dict:
    """A human-meaningful product type, so every MP4 is not one generic "video".

    ``operation`` is what the pipeline ran; ``product_type`` is what the user
    actually holds. They differ for narration, which is stored as a
    ``narrate_existing_video`` job but delivers a narrated video.
    """
    has_narration = _has_narration_track(artifacts, narration)
    if job.operation == "narrate_existing_video":
        label = "Narrated instructional video"
    elif job.operation == "render_timeline_v1":
        label = "Timeline render"
    elif job.operation == "render_test":
        label = "Test render"
    elif job.operation == "wan22_t2v":
        label = "Generated video"
    else:
        label = job.operation
    return {
        "product_type": label,
        "has_narration": has_narration,
        "audio_present": has_narration,
        "audio_duration_seconds": (tts or {}).get("audio_duration_seconds"),
        "timeline_seconds": (tts or {}).get("timeline_seconds"),
        "is_legacy_engine": (tts or {}).get("is_legacy_engine"),
    }


def _product_name(job: Job, source: MediaAsset | None, artifacts: list[WorkflowArtifact]) -> str:
    if source is not None:
        stem = Path(source.filename).stem
        suffix = "narrated" if job.operation == "narrate_existing_video" else job.operation
        return f"{stem} ({suffix})"
    if any(item.media_type in PREVIEW_MEDIA_TYPES for item in artifacts):
        return f"{job.operation} output"
    return job.operation


_PROBE_CACHE: dict[tuple[str, int, str], dict] = {}
_PROBE_CACHE_LIMIT = 256


def probe_enabled() -> bool:
    """Probe only where FFprobe exists; a listing must never fail on metadata."""
    return os.environ.get("DELIVERY_MEDIA_PROBE", "1") not in {"0", "false", "off"}


def _media_facts(video: WorkflowArtifact | None, root: Path = ARTIFACT_ROOT) -> dict | None:
    """Duration/resolution for a video, cached per (path, size, digest)."""
    if video is None:
        return None
    key = (video.relative_path, video.size_bytes, video.sha256)
    cached = _PROBE_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        path = private_file(root, video.relative_path)
    except (FileNotFoundError, ValueError):
        return None
    try:
        from . import narration

        info = narration.probe(path, lambda: None)
    except Exception:
        # ffprobe is unavailable in the API image; omit facts rather than fail.
        return None
    stream = next((item for item in info.get("streams", [])
                   if item.get("codec_type") == "video"), {})
    facts = {
        "duration_seconds": round(float(info.get("format", {}).get("duration") or 0), 3),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "video_codec": stream.get("codec_name"),
    }
    if len(_PROBE_CACHE) >= _PROBE_CACHE_LIMIT:
        _PROBE_CACHE.pop(next(iter(_PROBE_CACHE)))
    _PROBE_CACHE[key] = facts
    return facts


def list_jobs(db, project_id: str) -> list[Job]:
    """Delivery-eligible operations for a project, newest first."""
    from sqlalchemy import select

    return list(db.scalars(select(Job).where(
        Job.project_id == project_id,
        Job.operation.in_(tuple(DELIVERABLE_OPERATIONS)),
    ).order_by(Job.created_at.desc(), Job.id.desc())).all())


# ---------------------------------------------------------------------------
# Packages
# ---------------------------------------------------------------------------


def package_entries(db, job: Job,
                    artifacts: list[WorkflowArtifact]) -> list[tuple[str, WorkflowArtifact]]:
    """Assign collision-safe archive names, product files first."""
    ordered = sorted(
        artifacts,
        key=lambda item: (
            PACKAGE_PREFERRED_ORDER.index(item.filename)
            if item.filename in PACKAGE_PREFERRED_ORDER else len(PACKAGE_PREFERRED_ORDER),
            item.created_at, item.id,
        ),
    )
    used: set[str] = {"manifest.json"}
    entries: list[tuple[str, WorkflowArtifact]] = []
    for item in ordered:
        base = safe_filename(item.filename)
        name = base
        counter = 2
        while name.casefold() in {value.casefold() for value in used}:
            stem, dot, extension = base.rpartition(".")
            name = (f"{stem}__{counter}.{extension}" if dot
                    else f"{base}__{counter}")
            counter += 1
        used.add(name)
        entries.append((name, item))
    return entries


def package_files(db, job: Job, artifacts: list[WorkflowArtifact],
                  root: Path = ARTIFACT_ROOT) -> list[tuple[str, WorkflowArtifact]]:
    """The delivery files only: video, narration audio, captions, provenance.

    Working artefacts (analysis dumps, transcripts, per-frame evidence) legitimately
    exist on some jobs and must not be dropped from the archive silently, but they
    are not the product either. They are excluded here and the omission is stated
    in the manifest so a partial package is honest about what it is.
    """
    entries = package_entries(db, job, artifacts)
    if not entries:
        raise DeliveryError("deliverable_missing")
    files = [(name, item) for name, item in entries
             if item.filename not in PACKAGE_EXCLUDED_FILENAMES]
    return files or entries


def build_manifest(db, job: Job, entries: list[tuple[str, WorkflowArtifact]],
                   root: Path = ARTIFACT_ROOT, *,
                   excluded: list[dict] | None = None,
                   package_name: str | None = None) -> dict:
    provenance = provenance_for_job((item for _name, item in entries), root)
    narrator = _narration_provenance(db, job)
    source = db.get(MediaAsset, job.media_id) if job.media_id else None
    review = _review_summary(db, job)
    return {
        "schema_version": 1,
        "package": {
            "name": package_name or PACKAGE_FOLDER,
            "generated_at": datetime.now(UTC).isoformat(),
            "validator": "OJU Video Forge deliverable package",
            "contents": [name for name, _item in entries],
            "omitted_working_files": excluded or [],
        },
        "project_id": job.project_id,
        "job_id": job.id,
        "narration_id": narrator.id if narrator else None,
        "operation": job.operation,
        "workflow_status": job.status,
        "review_status": (review or {}).get("decision") or job.status,
        "review": review,
        "review_version": job.review_version,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "source_media": None if source is None else {
            "id": source.id, "filename": source.filename, "sha256": source.sha256,
            "size_bytes": source.size_bytes,
        },
        "generation": {
            "narration": _narration_facts(narrator, (provenance or {}).get("tts")),
            "tts": (provenance or {}).get("tts"),
            "transcription": (provenance or {}).get("transcription"),
            "render_profile": (provenance or {}).get("render_profile"),
            "render_codec": (provenance or {}).get("render_codec"),
            "ffmpeg_version": (provenance or {}).get("ffmpeg_version"),
            "output_sha256": (provenance or {}).get("output_sha256"),
            "script_revision": (provenance or {}).get("script_revision"),
        } if provenance or narrator else None,
        "artifacts": [
            {
                "name": name,
                "artifact_id": item.id,
                "filename": item.filename,
                "media_type": item.media_type,
                "kind": artifact_kind(item.filename, item.media_type),
                "sha256": item.sha256,
                "size_bytes": item.size_bytes,
                "created_at": item.created_at.isoformat() if item.created_at else None,
                "is_primary": item.id == job.artifact_id,
            }
            for name, item in entries
        ],
    }


def _open_entry(archive, info: zipfile.ZipInfo, path: Path, expected_sha256: str) -> None:
    """Stream one file into the archive, verifying its digest as it is copied."""
    digest = hashlib.sha256()
    with path.open("rb") as source, archive.open(info, "w") as target:
        for chunk in iter(lambda: source.read(CHUNK), b""):
            digest.update(chunk)
            target.write(chunk)
    if digest.hexdigest() != expected_sha256:
        raise DeliveryError("deliverable_integrity_failed")


def write_package(db, job: Job, destination: Path, root: Path = ARTIFACT_ROOT) -> dict:
    """Write the ZIP and return its manifest.

    Entries are stored uncompressed when they are already-compressed media so
    the archived bytes are bit-identical to the stored artifact; text and JSON
    are deflated. Nothing is loaded whole into memory. Archive paths are a single
    safe filename per entry - no directory component can traverse.
    """
    artifacts = artifacts_for_job(db, job)
    entries = package_files(db, job, artifacts, root)
    excluded = [
        {"filename": item.filename, "media_type": item.media_type,
         "size_bytes": item.size_bytes, "reason": "working_file"}
        for item in artifacts
        if item.filename in PACKAGE_EXCLUDED_FILENAMES
    ]
    manifest = build_manifest(db, job, entries, root, excluded=excluded)
    total = 0
    for _name, item in entries:
        total += item.size_bytes
    if total > MAX_PACKAGE_BYTES:
        raise DeliveryError("package_too_large")
    with zipfile.ZipFile(destination, "w", allowZip64=True) as archive:
        for name, item in entries:
            try:
                path = private_file(root, item.relative_path)
            except (FileNotFoundError, ValueError) as exc:
                raise DeliveryError("deliverable_missing") from exc
            if path.stat().st_size != item.size_bytes:
                raise DeliveryError("deliverable_integrity_failed")
            compression = (zipfile.ZIP_DEFLATED if item.media_type in PACKAGE_TEXT_TYPES
                           else zipfile.ZIP_STORED)
            info = zipfile.ZipInfo(name, date_time=_zip_time(item.created_at))
            info.compress_type = compression
            info.external_attr = 0o644 << 16
            _open_entry(archive, info, path, item.sha256)
        payload = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
        info = zipfile.ZipInfo("manifest.json", date_time=_zip_time(job.created_at))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        archive.writestr(info, payload)
    return manifest


def _zip_time(value) -> tuple[int, int, int, int, int, int]:
    if value is None:
        return (1980, 1, 1, 0, 0, 0)
    return (max(1980, value.year), value.month, value.day,
            value.hour, value.minute, value.second)


def package_filename(db, job: Job) -> str:
    narration = narration_for_job(db, job)
    stem = f"{job.project_id[:8]}-{job.id[:8]}"
    if narration is not None:
        stem = f"narration-{narration.id[:8]}-{job.id[:8]}"
    return f"oju-deliverable-{safe_filename(stem)}.zip"


def delivery_level(job: Job, artifacts: list[WorkflowArtifact], db,
                   *, allow_review: bool) -> Literal["approved_delivery", "review_access"]:
    """Decide what an authorized caller is actually being given."""
    if delivery_ready(db, job, artifacts):
        return "approved_delivery"
    if allow_review and review_accessible(db, job, artifacts):
        return "review_access"
    raise DeliveryError("delivery_not_approved")
