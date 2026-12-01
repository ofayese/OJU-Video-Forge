import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import AsyncConnection
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)
from redis import Redis
from sqlalchemy import func, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from . import deliverables as delivery
from . import narration as narration_media
from . import speech_providers
from .adapters import training_text_status
from .agents import (
    ALLOWED_TOOLS,
    AgentUnavailableError,
    get_agent_adapter,
    validate_agent_output,
)
from .audio_workflows import (
    MAX_AUDIO_BYTES,
    MAX_CAPTION_BYTES,
    AudioWorkflowError,
    canonical_hash,
    validate_audio,
    validate_captions,
)
from .auth import (
    SESSION_LIFETIME,
    AccountInput,
    Actor,
    get_current_actor,
    hash_password,
    hash_session_token,
    require_roles,
    verify_password,
)
from .config import get_settings
from .core import (
    ARTIFACT_ROOT,
    DATABASE_URL,
    REDIS_URL,
    AgentAudit,
    AgentProposal,
    AudioAsset,
    Audit,
    AuthSession,
    DispatchOutbox,
    Job,
    MediaArtifact,
    MediaAsset,
    Narration,
    NarrationRevision,
    Project,
    ProjectMembership,
    Review,
    SecurityEvent,
    User,
    WorkflowArtifact,
    get_db,
    transition,
)
from .dispatcher import dispatch_outbox
from .inference_coordination import InferenceCoordinationError, heavy_inference_lease
from .private_storage import private_file, write_private_file
from .rendering import RenderEngine, RenderError, parse_timeline
from .review import ArtifactIdentity, ReviewDecision, decide, eligible
from .training import (
    TrainingDraft,
    approved_procedure_revision,
    draft_digest,
    draft_matches_script,
    draft_script,
    update_training_provenance,
    validate_procedure,
    validate_script_evidence,
    validate_training_draft,
    validate_training_provenance,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="OJU Video Forge", version="0.1.0", docs_url=None, redoc_url=None, openapi_url="/openapi.json")
db_session = get_db


@app.middleware("http")
async def correlate_request(request: Request, call_next):
    correlation_id = uuid.uuid4().hex
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    logger.info(json.dumps({"event": "http_request", "correlation_id": correlation_id,
                            "method": request.method, "status": response.status_code}))
    return response

MAX_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_MULTIPART_OVERHEAD_BYTES = 1024 * 1024
MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
}


class UploadLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or not re.fullmatch(r"/v1/projects/[^/]+/media", scope["path"])):
            await self.app(scope, receive, send)
            return

        limit = MAX_UPLOAD_BYTES + MAX_MULTIPART_OVERHEAD_BYTES
        headers = dict(scope.get("headers", []))
        try:
            if int(headers.get(b"content-length", b"0")) > limit:
                await self._too_large(send)
                return
        except ValueError:
            await self._too_large(send)
            return

        body = tempfile.SpooledTemporaryFile(max_size=1024 * 1024)
        total = 0
        try:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                total += len(chunk)
                if total > limit:
                    await self._too_large(send)
                    return
                await run_in_threadpool(body.write, chunk)
                if not message.get("more_body", False):
                    break

            await run_in_threadpool(body.seek, 0)
            finished = False

            async def replay():
                nonlocal finished
                if finished:
                    return {"type": "http.disconnect"}
                chunk, position = await run_in_threadpool(
                    lambda: (body.read(65536), body.tell())
                )
                if not chunk:
                    finished = True
                    return {"type": "http.request", "body": b"", "more_body": False}
                return {"type": "http.request", "body": chunk, "more_body": position < total}

            await self.app(scope, replay, send)
        finally:
            await run_in_threadpool(body.close)

    @staticmethod
    async def _too_large(send):
        body = b'{"detail":"Upload request exceeds the configured size limit"}'
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})


app.add_middleware(UploadLimitMiddleware)


class CreateJob(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["render_test", "wan22_t2v", "render_timeline_v1", "narrate_existing_video"]
    project_id: str | None = None
    media_id: str | None = None
    prompt: str = Field(default="", max_length=1000)
    negative_prompt: str = Field(default="", max_length=1000)
    width: int = Field(default=512, strict=True, ge=256, le=1280)
    height: int = Field(default=288, strict=True, ge=144, le=720)
    frames: int = Field(default=33, strict=True, ge=17, le=81)
    fps: int = Field(default=16, strict=True, ge=8, le=24)
    seed: int = Field(default=42, strict=True, ge=0, le=2**32 - 1)

    @model_validator(mode="after")
    def validate_generation_controls(self):
        if self.operation == "narrate_existing_video" and (not self.project_id or not self.media_id):
            raise ValueError("Narration requires a project and uploaded source video")
        if self.operation == "wan22_t2v":
            if self.media_id is not None:
                raise ValueError("Wan text-to-video does not narrate or preserve uploaded media")
            if not self.project_id:
                raise ValueError("Project required for AI generation")
            if not self.prompt.strip():
                raise ValueError("Prompt required for AI generation")
            for value in (self.prompt, self.negative_prompt):
                if any(not char.isprintable() and char not in "\n\t" for char in value):
                    raise ValueError("Prompt contains unsupported control characters")
            if self.width % 32 or self.height % 32 or (self.frames - 1) % 4:
                raise ValueError("Generation dimensions and frame count must match the Wan workflow")
            if self.fps not in {8, 16, 24}:
                raise ValueError("Unsupported generation frame rate")
        return self


class CaptionCue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_ms: StrictInt
    end_ms: StrictInt
    text: str = Field(min_length=1, max_length=500)


class CreateAudioWorkflow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow_version: Literal[1]
    step: Literal["narration", "transcription", "captions"]
    audio_asset_id: str | None = None
    text: str | None = Field(default=None, max_length=2000)
    language: str = Field(default="en", pattern=r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
    captions: list[CaptionCue] | None = Field(default=None, max_length=1000)
    formats: list[Literal["srt", "vtt"]] = Field(
        default_factory=lambda: ["srt", "vtt"], min_length=1, max_length=2)


class JobResult(BaseModel):
    id: str
    operation: str
    project_id: str | None = None
    media_id: str | None = None
    status: str
    artifact: str | None = Field(description="Artifact ID for audio workflows or authenticated video download URL when ready")
    project_artifact_id: str | None = None
    error: str | None
    dispatch_attempts: int = 0
    dispatch_error: str | None = None
    review_contract_version: int = 1
    review_version: int = 0
    review_enabled: bool = Field(
        default_factory=lambda: get_settings().review_workflow_enabled
    )
    can_review: bool = False
    review_artifact: ArtifactIdentity | None = None


class NarrationStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    media_id: str
    options: dict = Field(default_factory=dict)


class NarrationEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    segments: list[dict] = Field(min_length=1, max_length=200)


class NarrationApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    decision: Literal["approved", "rejected"]


class ProcedureReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    steps: list[dict] = Field(min_length=1, max_length=200)
    comment: str = Field(default="", max_length=1000)


class TrainingDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    objectives: str = Field(default="", max_length=1000)
    learner_level: Literal["beginner", "intermediate", "advanced"] = "beginner"
    feedback: str = Field(default="", max_length=1000)


class TrainingDraftEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    draft: TrainingDraft


class NarrationOptionsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    voice: Literal["en-us", "en-gb"] = "en-us"
    rate: int = Field(default=160, strict=True, ge=100, le=220)
    audio_mode: Literal["replace", "mix", "preserve"] = "replace"
    original_volume: int = Field(default=20, strict=True, ge=0, le=100)
    narration_gain: int = Field(default=100, strict=True, ge=0, le=150)
    render_annotations: bool = False
    render_profile: Literal["source_passthrough", "h264_aac"] = "source_passthrough"
    # Engine selection. Defaults reproduce the previous espeak-ng behaviour, so
    # client compatibility is unchanged. A neural voice must be named explicitly.
    tts_provider: str = Field(default="espeak_ng", max_length=32)
    tts_voice: str = Field(default="", max_length=64)
    tts_model: str = Field(default="", max_length=128)
    tts_model_revision: str = Field(default="", max_length=128)
    tts_expressiveness: float | None = Field(default=None, ge=0.0, le=1.0)
    tts_pronunciation: list[dict] = Field(default_factory=list, max_length=32)
    # Declares that silent stretches are intentional (a screen demonstrated
    # without commentary). Without it, large silence is a coverage defect.
    intentional_silence: bool = False


class ReviewResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    contract_version: int
    job_id: str
    actor: str
    at: datetime
    artifact_id: str
    artifact_sha256: str
    expected_version: int
    version: int
    decision: str


READ_ROLES = ("viewer", "producer", "reviewer", "publisher", "auditor", "administrator", "agent_service")


def owned_job(db, job_id, actor):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if actor.user_id is not None:
        if not job.project_id:
            raise HTTPException(404, "Job not found")
        _owned_project(db, job.project_id, actor)
    elif job.owner != actor.name:
        raise HTTPException(404, "Job not found")
    return job


class AgentTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: str = Field(min_length=1, max_length=4000)


class AgentProposalResult(BaseModel):
    id: str
    project_id: str
    tool: str
    status: str


class AgentDecisionResult(BaseModel):
    id: str
    status: str
    job: JobResult | None = None


class ProjectResult(BaseModel):
    id: str
    name: str
    role: str | None = None


class MediaArtifactManifest(BaseModel):
    id: str
    project_id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str


class AudioAssetResult(BaseModel):
    id: str
    media_type: str
    size_bytes: int
    duration_ms: int
    sha256: str


def _owned_project(db: Session, project_id: str, actor: Actor) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    if actor.user_id is not None:
        membership = db.scalar(
            select(ProjectMembership.role).where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == actor.user_id,
            )
        )
        if membership is None:
            raise HTTPException(404, "Project not found")
    elif (
        project.owner != actor.name
        or db.scalar(
            select(ProjectMembership.id).where(
                ProjectMembership.project_id == project_id
            )
        )
        is not None
    ):
        raise HTTPException(404, "Project not found")
    return project


class UserResult(BaseModel):
    id: str
    username: str


class AuthSessionResult(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserResult


class ProjectInput(BaseModel):
    name: str = Field(min_length=1, max_length=128)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Project name cannot be blank.")
        return normalized


class ProjectMemberResult(BaseModel):
    username: str
    role: str


class ProjectMemberInput(BaseModel):
    role: Literal["viewer", "editor", "reviewer"]


def require_project_role(
    db: Session,
    actor: Actor,
    project_id: str,
    allowed_roles: set[str],
) -> tuple[Project, str]:
    if actor.user_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    row = db.execute(
        select(Project, ProjectMembership.role)
        .join(ProjectMembership, ProjectMembership.project_id == Project.id)
        .where(
            Project.id == project_id,
            ProjectMembership.user_id == actor.user_id,
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    project, role = row
    if role not in allowed_roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions")
    return project, role


def dev_self_review_policy(db: Session, actor: Actor, project_id: str, narration) -> dict | None:
    """Return the development self-review allowance for ``actor``, or None.

    AGENTS.md S9 requires the reviewer to differ from the requester. A single
    development environment may relax that for authorized project owners only:
    the flag must be explicitly enabled, ``APP_ENV`` must be ``development``,
    the project must be on the explicit allowlist, and the actor must be that
    project's authenticated owner. Everything else about the review (membership,
    narration/media identity, revision, evidence, audit) is unchanged - this only
    decides whether acting as requester and reviewer in one person is permitted.
    """
    settings = get_settings()
    if settings.app_env != "development" or not settings.dev_self_review_enabled:
        return None
    if project_id not in settings.dev_self_review_projects or actor.user_id is None:
        return None
    role = db.scalar(select(ProjectMembership.role).where(
        ProjectMembership.project_id == project_id,
        ProjectMembership.user_id == actor.user_id,
    ))
    if role != "owner":
        return None
    return {
        "policy": "development_self_review",
        "app_env": settings.app_env,
        "project_id": project_id,
        "actor_user_id": actor.user_id,
        "requester_user_id": _narration_requester_user_id(db, narration),
    }


def _narration_requester_user_id(db: Session, narration) -> str | None:
    """Record who requested the narration without mutating any existing row."""
    job = db.get(Job, narration.job_id) if narration.job_id else None
    return job.owner_principal_id if job is not None else None


def _is_project_membership_conflict(exc: IntegrityError) -> bool:
    original = exc.orig
    if (
        getattr(getattr(original, "diag", None), "constraint_name", None)
        == "uq_project_memberships_project_user"
    ):
        return True
    return (
        getattr(original, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE
        and str(original)
        == "UNIQUE constraint failed: project_memberships.project_id, project_memberships.user_id"
    )


def _artifact_url(job: Job) -> str | None:
    if job.operation == "audio_workflow":
        return job.artifact
    if job.operation == "narrate_existing_video":
        if job.status == "awaiting_review" and job.project_id and job.artifact_id:
            return f"/v1/projects/{job.project_id}/artifacts/{job.artifact_id}"
        return None
    return f"/v1/jobs/{job.id}/artifact" if job.status == "awaiting_review" and job.artifact else None


def reject_agent_service(actor: Actor) -> None:
    if "agent_service" in actor.roles:
        raise HTTPException(403, "Human user required")


@app.get("/health/live", include_in_schema=False)
def live():
    return {"ok": True}


DATABASE_PROBE_TIMEOUT_SECONDS = 1.5
DATABASE_CLOSE_TIMEOUT_SECONDS = 0.1


async def _database_probe():
    connection = None
    try:
        connection = await AsyncConnection.connect(
            make_url(DATABASE_URL)
            .set(drivername="postgresql")
            .render_as_string(hide_password=False),
            connect_timeout=1,
            options="-c statement_timeout=1000",
        )
        await connection.execute("SELECT version_num FROM alembic_version")
        return True
    except Exception:
        return False
    finally:
        if connection is not None:
            try:
                await asyncio.wait_for(
                    connection.close(), timeout=DATABASE_CLOSE_TIMEOUT_SECONDS
                )
            except Exception:
                pass


async def _database_ready():
    try:
        return await asyncio.wait_for(
            _database_probe(), timeout=DATABASE_PROBE_TIMEOUT_SECONDS
        )
    except Exception:
        return False


@app.get("/health/ready", include_in_schema=False)
async def ready():
    dependencies = {"database": await _database_ready(), "redis": False}
    redis_client = None
    try:
        redis_client = Redis.from_url(
            REDIS_URL, socket_connect_timeout=1, socket_timeout=1
        )
        redis_client.ping()
        dependencies["redis"] = True
    except Exception:
        pass
    finally:
        if redis_client is not None:
            try:
                redis_client.close()
            except Exception:
                pass

    is_ready = all(dependencies.values())
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "ready": is_ready,
            "required": dependencies,
            "optional": {"gpu": "not_required", "cloud": "not_required"},
        },
    )


@app.get("/health/stack", include_in_schema=False)
def stack_health(actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session)):
    import shutil

    from rq import Queue, Worker

    connection = Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        workers = Worker.all(connection=connection)
        queue_depth = Queue("video", connection=connection).count
        active_workers = sum(worker.get_state() in {"idle", "busy"} for worker in workers)
    except Exception as exc:
        logger.warning("Stack queue probe failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Queue health unavailable") from exc
    finally:
        connection.close()
    states = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    free_bytes = shutil.disk_usage(ARTIFACT_ROOT).free
    return {"workers": active_workers, "queue_depth": queue_depth, "job_states": states,
            "disk_free_bytes": free_bytes, "disk_capacity_ok": free_bytes >= 768 * 1024 * 1024}


@app.post(
    "/v1/auth/register",
    response_model=UserResult,
    status_code=status.HTTP_201_CREATED,
    operation_id="registerLocalUser",
)
def register_user(payload: AccountInput, db: Session = Depends(db_session)):
    user = User(
        id=str(uuid.uuid4()),
        username=payload.username,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.flush()
        db.add(SecurityEvent(user_id=user.id, action="account_registered"))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if db.scalar(select(User.id).where(User.username == payload.username)) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Username is already registered") from exc
        raise
    return UserResult(id=user.id, username=user.username)


@app.post(
    "/v1/auth/session",
    response_model=AuthSessionResult,
    operation_id="createLocalSession",
)
def create_session(payload: AccountInput, db: Session = Depends(db_session)):
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or user.disabled or not verify_password(payload.password, user.password_hash):
        db.add(SecurityEvent(user_id=user.id if user else None, action="login_failed"))
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + SESSION_LIFETIME
    session = AuthSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        token_hash=hash_session_token(token),
        expires_at=expires_at,
    )
    db.add(session)
    db.add(SecurityEvent(user_id=user.id, action="login_succeeded"))
    db.commit()
    return AuthSessionResult(
        access_token=token,
        expires_at=expires_at,
        user=UserResult(id=user.id, username=user.username),
    )


@app.get("/v1/auth/session", response_model=UserResult, operation_id="getLocalSession")
def get_session(actor: Actor = Depends(require_roles("viewer"))):
    if actor.user_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A local user session is required")
    return UserResult(id=actor.user_id, username=actor.name)


@app.delete("/v1/auth/session", status_code=status.HTTP_204_NO_CONTENT, operation_id="revokeLocalSession")
def revoke_session(
    actor: Actor = Depends(require_roles("viewer")),
    db: Session = Depends(db_session),
):
    if actor.user_id is None or actor.session_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A local user session is required")
    session = db.get(AuthSession, actor.session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.add(SecurityEvent(user_id=actor.user_id, action="logout"))
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/v1/projects",
    response_model=ProjectResult,
    status_code=status.HTTP_201_CREATED,
    operation_id="createProject",
)
def create_project(
    payload: ProjectInput,
    actor: Actor = Depends(
        require_roles(
            "viewer",
            "producer",
            "administrator",
            "agent_service",
        )
    ),
    db: Session = Depends(db_session),
):
    reject_agent_service(actor)
    if actor.user_id is None and not {"producer", "administrator", "agent_service"}.intersection(actor.roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    project = Project(id=str(uuid.uuid4()), owner=actor.name, name=payload.name)
    db.add(project)
    if actor.user_id is not None:
        db.flush()
        db.add(
            ProjectMembership(
                project_id=project.id,
                user_id=actor.user_id,
                role="owner",
            )
        )
    db.commit()
    return ProjectResult(
        id=project.id,
        name=project.name,
        role="owner" if actor.user_id is not None else None,
    )


@app.get(
    "/v1/projects/{project_id}",
    response_model=ProjectResult,
    operation_id="getProject",
)
def get_project(
    project_id: str,
    actor: Actor = Depends(
        require_roles(
            "viewer",
            "producer",
            "reviewer",
            "publisher",
            "auditor",
            "administrator",
            "agent_service",
        )
    ),
    db: Session = Depends(db_session),
):
    project = _owned_project(db, project_id, actor)
    role = None
    if actor.user_id is not None:
        role = db.scalar(
            select(ProjectMembership.role).where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == actor.user_id,
            )
        )
    return ProjectResult(id=project.id, name=project.name, role=role)


@app.post("/v1/projects/{project_id}/audio", response_model=AudioAssetResult, status_code=201)
def upload_audio(
    project_id: str,
    upload: UploadFile = File(...),
    actor: Actor = Depends(require_roles("producer", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    project = _owned_project(db, project_id, actor)
    try:
        content = upload.file.read(MAX_AUDIO_BYTES + 1)
        if len(content) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Audio exceeds the supported size")
        metadata = validate_audio(content)
    except AudioWorkflowError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        upload.file.close()

    asset_id = str(uuid.uuid4())
    relative_path = f"projects/{project.id}/audio/{asset_id}.wav"
    try:
        write_private_file(ARTIFACT_ROOT, relative_path, content)
        asset = AudioAsset(
            id=asset_id,
            project_id=project.id,
            owner=actor.name,
            relative_path=relative_path,
            media_type="audio/wav",
            sha256=hashlib.sha256(content).hexdigest(),
            size_bytes=len(content),
            duration_ms=metadata["duration_ms"],
        )
        db.add(asset)
        db.commit()
    except Exception as exc:
        try:
            private_file(ARTIFACT_ROOT, relative_path).unlink(missing_ok=True)
        except (FileNotFoundError, ValueError):
            pass
        raise HTTPException(503, "Audio storage is unavailable") from exc
    return AudioAssetResult(
        id=asset.id,
        media_type=asset.media_type,
        size_bytes=asset.size_bytes,
        duration_ms=asset.duration_ms,
        sha256=asset.sha256,
    )


@app.get("/v1/projects", response_model=list[ProjectResult], operation_id="listProjects")
def list_projects(
    actor: Actor = Depends(
        require_roles(
            "viewer",
            "producer",
            "reviewer",
            "publisher",
            "auditor",
            "administrator",
            "agent_service",
        )
    ),
    db: Session = Depends(db_session),
):
    if actor.user_id is None:
        rows = db.scalars(
            select(Project)
            .where(Project.owner == actor.name)
            .where(
                ~select(ProjectMembership.id)
                .where(ProjectMembership.project_id == Project.id)
                .exists()
            )
            .order_by(Project.created_at.desc(), Project.id)
        )
        return [ProjectResult(id=project.id, name=project.name) for project in rows]
    rows = db.execute(
        select(Project, ProjectMembership.role)
        .join(ProjectMembership, ProjectMembership.project_id == Project.id)
        .where(ProjectMembership.user_id == actor.user_id)
        .order_by(Project.created_at.desc(), Project.id)
    )
    return [
        ProjectResult(id=project.id, name=project.name, role=role)
        for project, role in rows
    ]


@app.patch(
    "/v1/projects/{project_id}",
    response_model=ProjectResult,
    operation_id="updateProject",
)
def update_project(
    project_id: str,
    payload: ProjectInput,
    actor: Actor = Depends(require_roles("viewer")),
    db: Session = Depends(db_session),
):
    project, role = require_project_role(db, actor, project_id, {"editor", "owner"})
    project.name = payload.name
    db.commit()
    return ProjectResult(id=project.id, name=project.name, role=role)


@app.get(
    "/v1/projects/{project_id}/members",
    response_model=list[ProjectMemberResult],
    operation_id="listProjectMembers",
)
def list_project_members(
    project_id: str,
    actor: Actor = Depends(require_roles("viewer")),
    db: Session = Depends(db_session),
):
    require_project_role(db, actor, project_id, {"viewer", "editor", "owner"})
    rows = db.execute(
        select(User.username, ProjectMembership.role)
        .join(ProjectMembership, ProjectMembership.user_id == User.id)
        .where(ProjectMembership.project_id == project_id)
        .order_by(User.username)
    )
    return [ProjectMemberResult(username=username, role=role) for username, role in rows]


@app.put(
    "/v1/projects/{project_id}/members/{username}",
    response_model=ProjectMemberResult,
    operation_id="setProjectMember",
)
def set_project_member(
    project_id: str,
    username: str,
    payload: ProjectMemberInput,
    actor: Actor = Depends(require_roles("viewer")),
    db: Session = Depends(db_session),
):
    require_project_role(db, actor, project_id, {"owner"})
    user = db.scalar(select(User).where(User.username == username.casefold()))
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    membership = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user.id,
        )
    )
    if membership is None:
        membership = ProjectMembership(
            project_id=project_id,
            user_id=user.id,
            role=payload.role,
        )
        db.add(membership)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if not _is_project_membership_conflict(exc):
                raise
            membership = db.scalar(
                select(ProjectMembership).where(
                    ProjectMembership.project_id == project_id,
                    ProjectMembership.user_id == user.id,
                )
            )
            if membership is None:
                raise
            if membership.role == "owner":
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "The project owner role cannot be changed",
                ) from exc
            membership.role = payload.role
            db.commit()
    else:
        if membership.role == "owner":
            raise HTTPException(status.HTTP_409_CONFLICT, "The project owner role cannot be changed")
        membership.role = payload.role
        db.commit()
    return ProjectMemberResult(username=user.username, role=membership.role)


@app.delete(
    "/v1/projects/{project_id}/members/{username}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="removeProjectMember",
)
def remove_project_member(
    project_id: str,
    username: str,
    actor: Actor = Depends(require_roles("viewer")),
    db: Session = Depends(db_session),
):
    require_project_role(db, actor, project_id, {"owner"})
    membership = db.scalar(
        select(ProjectMembership)
        .join(User, ProjectMembership.user_id == User.id)
        .where(
            ProjectMembership.project_id == project_id,
            User.username == username.casefold(),
        )
    )
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project member not found")
    if membership.role == "owner":
        raise HTTPException(status.HTTP_409_CONFLICT, "The project owner cannot be removed")
    db.delete(membership)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
def _private_media_directory(project_id: str) -> tuple[Path, Path]:
    root = ARTIFACT_ROOT
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = root.resolve(strict=True)
    root.chmod(0o700)
    directory = root / "projects" / project_id / "media"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    resolved = directory.resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_dir():
        raise HTTPException(500, "Private media storage is unavailable")
    for path in (root / "projects", root / "projects" / project_id, resolved):
        path.chmod(0o700)
    return root, resolved


def _manifest(artifact: MediaArtifact) -> MediaArtifactManifest:
    return MediaArtifactManifest(
        id=artifact.id,
        project_id=artifact.project_id,
        filename=artifact.original_filename,
        content_type=artifact.content_type,
        size_bytes=artifact.size_bytes,
        sha256=artifact.sha256,
    )


@app.get("/v1/projects/{project_id}/media", response_model=list[MediaArtifactManifest])
def list_media(project_id: str, actor: Actor = Depends(require_roles(*READ_ROLES)),
               db: Session = Depends(db_session)):
    _owned_project(db, project_id, actor)
    return [_manifest(asset) for asset in db.scalars(select(MediaArtifact).where(
        MediaArtifact.project_id == project_id,
    ).order_by(MediaArtifact.created_at, MediaArtifact.id))]


@app.get("/v1/projects/{project_id}/media/{media_id}", response_model=MediaArtifactManifest)
def get_media(project_id: str, media_id: str, actor: Actor = Depends(require_roles(*READ_ROLES)),
              db: Session = Depends(db_session)):
    _owned_project(db, project_id, actor)
    media = db.get(MediaArtifact, media_id)
    if not media or media.project_id != project_id:
        raise HTTPException(404, "Media not found")
    return _manifest(media)


class TimelineJobInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["render_timeline_v1"]
    timeline: dict


def _timeline_job_spec(db: Session, project_id: str, timeline: dict) -> dict:
    normalized = json.loads(json.dumps(timeline))
    clips = normalized.get("clips")
    if not isinstance(clips, list) or not 1 <= len(clips) <= 16:
        raise HTTPException(422, "Expected 1-16 clips")
    references = clips + ([normalized["audio"]] if "audio" in normalized else [])
    identities = {}
    for reference in references:
        if not isinstance(reference, dict) or "path" in reference:
            raise HTTPException(422, "Media must be referenced by ID")
        media_id = reference.pop("media_id", None)
        if not isinstance(media_id, str):
            raise HTTPException(422, "Media ID required")
        media = db.get(MediaAsset, media_id)
        if media is None or media.project_id != project_id:
            raise HTTPException(404, "Media not found")
        filename = f"{media.id}{Path(media.storage_key).suffix.lower()}"
        reference["path"] = filename
        identities[media.id] = {
            "id": media.id, "path": filename, "storage_key": media.storage_key,
            "sha256": media.sha256, "size_bytes": media.size_bytes,
        }
    try:
        normalized = parse_timeline(json.dumps(normalized, ensure_ascii=False, separators=(",", ":")))
    except RenderError as exc:
        raise HTTPException(422, str(exc)) from exc
    if sum(item["size_bytes"] for item in identities.values()) > 512 * 1024 * 1024:
        raise HTTPException(413, "Timeline input quota exceeded")
    return {"timeline": normalized, "input_manifest": list(identities.values())}


@app.post("/v1/projects/{project_id}/jobs", response_model=JobResult, status_code=202)
def submit_timeline(
    project_id: str, payload: TimelineJobInput,
    actor: Actor = Depends(require_roles("viewer")),
    db: Session = Depends(db_session),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
):
    require_project_role(db, actor, project_id, {"owner", "editor"})
    spec = _timeline_job_spec(db, project_id, payload.timeline)
    existing = db.scalar(select(Job).where(
        Job.owner == actor.name, Job.idempotency_key == idempotency_key,
    ))
    if existing:
        if existing.project_id != project_id or existing.operation != payload.operation or existing.spec != spec:
            raise HTTPException(409, "Idempotency-Key already used for a different request")
        return _job_result(existing, actor)
    job = Job(id=str(uuid.uuid4()), owner=actor.name, project_id=project_id,
              operation=payload.operation, spec=spec, status="dispatch_pending",
              idempotency_key=idempotency_key)
    try:
        db.add(job)
        db.flush()
        db.add(DispatchOutbox(job_id=job.id, status="pending"))
        db.add(Audit(job_id=job.id, actor=actor.name, action="dispatch_pending"))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(select(Job).where(
            Job.owner == actor.name, Job.idempotency_key == idempotency_key,
        ))
        if (existing and existing.project_id == project_id
                and existing.operation == payload.operation and existing.spec == spec):
            return _job_result(existing, actor)
        raise HTTPException(409, "Job request conflicts with an existing request") from exc
    dispatch_outbox(job.id)
    db.refresh(job)
    return _job_result(job, actor)


@app.post(
    "/v1/projects/{project_id}/media",
    response_model=MediaArtifactManifest,
    status_code=201,
    operation_id="uploadProjectMedia",
)
def upload_project_media(
    project_id: str,
    file: UploadFile = File(),
    actor: Actor = Depends(require_roles("viewer", "producer", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    project = _owned_project(db, project_id, actor)
    if actor.user_id is not None:
        require_project_role(db, actor, project_id, {"owner", "editor"})
    elif not {"producer", "administrator", "agent_service"} & set(actor.roles):
        raise HTTPException(403, "Insufficient permissions")
    filename = file.filename or ""
    if (len(filename) > 255 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*", filename)
            or filename in {".", ".."} or ".." in filename
            or "/" in filename or "\\" in filename):
        raise HTTPException(400, "Invalid media filename")
    suffix = Path(filename).suffix.lower()
    content_type = MEDIA_TYPES.get(suffix)
    if not content_type or file.content_type != content_type:
        raise HTTPException(415, "Unsupported media type")

    root, directory = _private_media_directory(project.id)
    artifact_id = str(uuid.uuid4())
    destination = directory / f"{artifact_id}{suffix}"
    digest = hashlib.sha256()
    size = 0
    created = False
    try:
        with destination.open("xb") as output:
            created = True
            os.chmod(destination, 0o600)
            while chunk := file.file.read(65536):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Media exceeds the configured size limit")
                output.write(chunk)
                digest.update(chunk)
        if size == 0:
            raise HTTPException(400, "Media file must not be empty")
        try:
            RenderEngine(root).inspect_media(destination)
        except RenderError as exc:
            raise HTTPException(415, "Media metadata is invalid or unsupported") from exc

        storage_key = destination.relative_to(root).as_posix()
        artifact = MediaArtifact(
            id=artifact_id,
            project_id=project.id,
            original_filename=filename,
            content_type=content_type,
            size_bytes=size,
            sha256=digest.hexdigest(),
            storage_key=storage_key,
        )
        db.add(artifact)
        db.add(
            MediaAsset(
                id=artifact_id,
                project_id=project.id,
                filename=filename,
                media_type=content_type,
                size_bytes=size,
                sha256=digest.hexdigest(),
                storage_key=storage_key,
            )
        )
        db.commit()
        return _manifest(artifact)
    except BaseException:
        db.rollback()
        if created:
            destination.unlink(missing_ok=True)
        raise


@app.get("/v1/projects/{project_id}/audio/{asset_id}")
def get_audio(
    project_id: str,
    asset_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "publisher", "auditor", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    _owned_project(db, project_id, actor)
    asset = db.get(AudioAsset, asset_id)
    if not asset or asset.project_id != project_id or asset.owner != actor.name:
        raise HTTPException(404, "Audio asset not found")
    try:
        path = private_file(ARTIFACT_ROOT, asset.relative_path)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(404, "Audio asset not found") from exc
    return FileResponse(path, media_type=asset.media_type, filename=f"{asset.id}.wav")


@app.post("/v1/projects/{project_id}/workflows", response_model=JobResult, status_code=202)
def create_audio_workflow(
    project_id: str,
    payload: CreateAudioWorkflow,
    actor: Actor = Depends(require_roles("producer", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    project = _owned_project(db, project_id, actor)
    if payload.step == "narration":
        if not payload.text or not payload.text.strip() or payload.captions is not None:
            raise HTTPException(422, "Narration requires text and no caption input")
    elif payload.step == "transcription":
        if not payload.audio_asset_id or payload.text is not None or payload.captions is not None:
            raise HTTPException(422, "Transcription requires a project audio asset")
    elif payload.captions is None or payload.text is not None:
        raise HTTPException(422, "Caption export requires caption cues")
    if payload.step != "captions" and payload.formats != ["srt", "vtt"]:
        raise HTTPException(422, "Formats apply only to caption export")
    if len(set(payload.formats)) != len(payload.formats):
        raise HTTPException(422, "Subtitle formats must be unique")
    if payload.captions is not None:
        try:
            normalized_captions = validate_captions(
                [cue.model_dump() for cue in payload.captions])
        except AudioWorkflowError as exc:
            raise HTTPException(422, str(exc)) from exc
        if len(json.dumps(normalized_captions, ensure_ascii=False).encode("utf-8")) > MAX_CAPTION_BYTES:
            raise HTTPException(413, "Caption input exceeds the supported size")

    audio_asset = None
    if payload.audio_asset_id is not None:
        audio_asset = db.get(AudioAsset, payload.audio_asset_id)
        if (not audio_asset or audio_asset.project_id != project.id
                or audio_asset.owner != actor.name):
            raise HTTPException(404, "Audio asset not found")
    if payload.step == "transcription" and audio_asset is None:
        raise HTTPException(404, "Audio asset not found")

    spec = payload.model_dump(mode="json", exclude_none=True)
    input_hashes = []
    if audio_asset:
        input_hashes.append({
            "asset_id": audio_asset.id,
            "sha256": audio_asset.sha256,
            "size_bytes": audio_asset.size_bytes,
        })
    if payload.captions is not None:
        input_hashes.append({
            "kind": "caption_cues",
            "sha256": canonical_hash(normalized_captions),
        })
    if payload.text is not None:
        input_hashes.append({
            "kind": "narration_text",
            "sha256": hashlib.sha256(payload.text.encode("utf-8")).hexdigest(),
        })
    spec["input_manifest"] = input_hashes
    spec["attempt"] = 1
    job = Job(
        id=str(uuid.uuid4()),
        owner=actor.name,
        project_id=project.id,
        operation="audio_workflow",
        status="dispatch_pending",
        spec=spec,
    )
    db.add(job)
    db.flush()
    db.add(DispatchOutbox(job_id=job.id, status="pending"))
    db.add(Audit(job_id=job.id, actor=actor.name, action="dispatch_pending"))
    db.commit()
    dispatch_outbox(job.id)
    db.refresh(job)
    return _job_result(job, actor)


@app.get("/v1/projects/{project_id}/workflows/{job_id}", response_model=JobResult)
def get_audio_workflow(
    project_id: str,
    job_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "publisher", "auditor", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    _owned_project(db, project_id, actor)
    job = db.get(Job, job_id)
    if (
        actor.user_id is not None
        or not job
        or job.project_id != project_id
        or job.owner != actor.name
    ):
        raise HTTPException(404, "Workflow job not found")
    return _job_result(job, actor)


@app.post("/v1/projects/{project_id}/workflows/{job_id}/retry", response_model=JobResult, status_code=202)
def retry_audio_workflow(
    project_id: str,
    job_id: str,
    actor: Actor = Depends(require_roles("producer", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    _owned_project(db, project_id, actor)
    original = db.get(Job, job_id)
    if (not original or original.project_id != project_id or original.owner != actor.name
            or original.operation != "audio_workflow"):
        raise HTTPException(404, "Workflow job not found")
    if original.status == "dispatch_pending":
        outbox = db.get(DispatchOutbox, original.id)
        if outbox is None:
            raise HTTPException(409, "Dispatch intent is unavailable")
        outbox.status = "pending"
        outbox.available_at = datetime.now(UTC)
        outbox.lease_expires_at = None
        db.add(Audit(job_id=original.id, actor=actor.name, action="retry_requested"))
        db.commit()
        if not dispatch_outbox(original.id):
            db.refresh(original)
            raise HTTPException(503, "Workflow dispatch is unavailable; retry later")
        db.refresh(original)
        return _job_result(original, actor)
    attempt = original.spec.get("attempt", 1)
    if original.status != "failed" or type(attempt) is not int or attempt >= 3:
        raise HTTPException(409, "Workflow is not eligible for retry")
    if db.query(Job.id).filter(Job.retry_of_id == original.id).first():
        raise HTTPException(409, "Workflow retry has already been created")
    job = Job(
        id=str(uuid.uuid4()),
        owner=original.owner,
        project_id=original.project_id,
        retry_of_job_id=original.id,
        operation=original.operation,
        status="dispatch_pending",
        spec={**original.spec, "attempt": attempt + 1},
    )
    try:
        db.add(job)
        db.flush()
        db.add(DispatchOutbox(job_id=job.id, status="pending"))
        db.add(Audit(job_id=original.id, actor=actor.name, action="retry_requested"))
        db.add(Audit(job_id=job.id, actor=actor.name, action="retry_created"))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Workflow retry has already been created") from exc
    dispatch_outbox(job.id)
    db.refresh(job)
    return _job_result(job, actor)


@app.get(
    "/v1/projects/{project_id}/artifacts/{artifact_id}",
    operation_id="getProjectArtifact",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                content_type: {"schema": {"type": "string", "format": "binary"}}
                for content_type in (*MEDIA_TYPES.values(), "application/json", "text/vtt", "application/x-subrip")
            }
        }
    },
)
def get_project_artifact(
    project_id: str,
    artifact_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "publisher", "auditor", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    project = _owned_project(db, project_id, actor)
    workflow_artifact = db.get(WorkflowArtifact, artifact_id)
    if workflow_artifact is not None:
        if (workflow_artifact.project_id != project.id
                or (actor.user_id is None and workflow_artifact.owner != actor.name)):
            raise HTTPException(404, "Artifact not found")
        try:
            path = private_file(ARTIFACT_ROOT, workflow_artifact.relative_path)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(404, "Artifact not found") from exc
        expected_size = workflow_artifact.size_bytes
        expected_sha256 = workflow_artifact.sha256
        media_type = workflow_artifact.media_type
        filename = workflow_artifact.filename
        audit_job_id = workflow_artifact.job_id
    else:
        artifact = db.get(MediaArtifact, artifact_id)
        if not artifact or artifact.project_id != project.id:
            raise HTTPException(404, "Artifact not found")
        try:
            path = private_file(ARTIFACT_ROOT, artifact.storage_key)
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "Artifact not found") from exc
        expected_size = artifact.size_bytes
        expected_sha256 = artifact.sha256
        media_type = artifact.content_type
        filename = artifact.original_filename
        audit_job_id = None

    digest = hashlib.sha256()
    with path.open("rb") as media:
        for chunk in iter(lambda: media.read(1024 * 1024), b""):
            digest.update(chunk)
    if path.stat().st_size != expected_size or digest.hexdigest() != expected_sha256:
        raise HTTPException(409, "Artifact integrity check failed")
    if audit_job_id is not None:
        db.add(Audit(job_id=audit_job_id, actor=actor.name, action="artifact_download"))
        db.commit()
    return FileResponse(
        path,
        media_type=media_type,
        filename=filename,
        headers={"X-Content-SHA256": expected_sha256},
    )


@app.exception_handler(delivery.DeliveryError)
async def _delivery_error_handler(request, exc: delivery.DeliveryError):
    """Map a delivery failure to a stable code, never a host path or provider text.

    Media-ticket failures must be 403, not 409: they are an authentication
    substitute, and a 401 would make the SPA sign the user out for a merely
    expired playback URL.
    """
    code = exc.code
    if code.startswith("media_ticket"):
        return JSONResponse({"detail": code}, status_code=403)
    if code.startswith("deliverable"):
        return JSONResponse({"detail": code}, status_code=404)
    return JSONResponse({"detail": code}, status_code=409)


# Delivery listing ceiling. Every operation row for a project is returned by
# default; an explicit ``limit`` pages a project with a long history.
_DELIVERY_DEFAULT_LIMIT = 100
_DELIVERY_MAX_LIMIT = 500


@app.get("/v1/projects/{project_id}/deliverables", operation_id="listProjectDeliverables")
def list_project_deliverables(
    project_id: str,
    limit: int = _DELIVERY_DEFAULT_LIMIT,
    offset: int = 0,
    actor: Actor = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(db_session),
):
    """Finished outputs of a project, newest first.

    Every narration/render job is listed, including processing and failed ones,
    because the operator needs to see *why* something is not downloadable.
    ``delivery_ready`` is true only for a human-approved artifact; quarantined
    narrations are excluded entirely and appear only as a count.
    """
    project, role = _delivery_project(db, actor, project_id)
    jobs = delivery.list_jobs(db, project.id)
    visible: list[Job] = []
    quarantined = 0
    for job in jobs:
        if delivery.is_quarantined(db, job):
            quarantined += 1
            continue
        visible.append(job)
    limit = max(1, min(int(limit), _DELIVERY_MAX_LIMIT))
    offset = max(0, int(offset))
    page = visible[offset:offset + limit]
    rows = []
    for job in page:
        row = delivery.describe_job(db, job, ARTIFACT_ROOT)
        can_review = role in delivery.REVIEW_ACCESS_ROLES
        row["can_download"] = row["delivery_ready"] or (
            row["review_accessible"] and can_review)
        row["can_package"] = row["delivery_ready"]
        row["review_access"] = (not row["delivery_ready"]) and row["review_accessible"]
        rows.append(row)
    return {
        "project_id": project.id,
        "role": role,
        "deliverables": rows,
        "total": len(visible),
        "limit": limit,
        "offset": offset,
        "excluded_count": quarantined,
    }


def _delivery_project(db, actor, project_id):
    """Resolve the caller's project role, or 404 so membership is not disclosed."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    role = None
    if actor.user_id is not None:
        role = db.scalar(select(ProjectMembership.role).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == actor.user_id,
        ))
    if role is None and actor.user_id is None and project.owner == actor.name:
        role = "owner"
    if role is None:
        # Do not reveal that the project exists to a non-member.
        raise HTTPException(404, "Project not found")
    return project, role


def _delivery_artifact(db, actor, project_id, job_id, artifact_id, allow_review, role):
    """Resolve + authorize + integrity-check one artifact; audit the access."""
    project, _caller_role = _delivery_project(db, actor, project_id)
    try:
        job, ref = delivery.resolve_artifact(db, project.id, job_id, artifact_id, ARTIFACT_ROOT)
        artifacts = delivery.artifacts_for_job(db, job)
        level = delivery.delivery_level(
            job, artifacts, db,
            allow_review=allow_review and role in delivery.REVIEW_ACCESS_ROLES,
        )
        delivery.verify_digest(ref)
    except delivery.DeliveryError as exc:
        code = exc.code
        if code == "deliverable_integrity_failed":
            raise HTTPException(409, "Artifact integrity check failed") from None
        if code == "delivery_not_approved":
            raise HTTPException(403, "This output is not approved for delivery") from None
        raise HTTPException(404, "Artifact not found") from None
    db.add(Audit(job_id=job.id, actor=actor.name, action=f"deliverable_download:{level}"))
    db.commit()
    return job, ref, level


def _ticket_actor(db, ticket: str) -> Actor:
    """Re-authenticate a playback ticket as the session that requested it.

    The ticket carries no authority of its own beyond "this session may read
    this artifact": the underlying session must still exist, be unrevoked and
    unexpired, and belong to an enabled user. Binding the ticket to the exact
    URL target is proven separately by ``verify_media_ticket`` on the route.
    """
    claims = delivery.decode_media_ticket(ticket, root=ARTIFACT_ROOT)
    session = db.get(AuthSession, claims.session_id) if claims.session_id else None
    if session is None:
        raise delivery.DeliveryError("media_ticket_invalid")
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    user = db.get(User, session.user_id)
    if (session.revoked_at is not None or expires_at <= datetime.now(UTC)
            or user is None or user.disabled):
        raise delivery.DeliveryError("media_ticket_invalid")
    return Actor(
        name=user.username,
        roles=["viewer", "administrator"] if user.administrator else ["viewer"],
        provider="local",
        user_id=user.id,
        session_id=session.id,
    )


def _playback_actor(request: Request, project_id: str, job_id: str, artifact_id: str,
                    actor: Actor, db: Session) -> tuple[Actor, str]:
    """Bind a playback ticket (if any) to the exact URL target it was minted for."""
    ticket = request.query_params.get("ticket", "")
    if not ticket:
        return actor, "session"
    claims = delivery.verify_media_ticket(
        ticket, project_id=project_id, job_id=job_id, artifact_id=artifact_id,
        root=ARTIFACT_ROOT)
    if actor.session_id is not None and actor.session_id != claims.session_id:
        raise delivery.DeliveryError("media_ticket_mismatch")
    return actor, "ticket"


def _media_response_headers(ref: delivery.ArtifactRef, *, inline: bool,
                            ticket: str | None = None) -> dict[str, str]:
    headers = {
        "Content-Disposition": (delivery.inline_disposition(ref.filename) if inline
                                else delivery.content_disposition(ref.filename)),
        "X-Content-SHA256": ref.sha256,
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if ticket:
        # The preview URL is a short-lived capability; the page origin may read
        # the bytes but no other origin is granted, and no script inherits it.
        headers["Cross-Origin-Resource-Policy"] = "same-origin"
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return headers


def _stream_artifact(ref: delivery.ArtifactRef, request: Request, *, inline: bool = False,
                     ticket: str | None = None):
    try:
        window = delivery.parse_range(request.headers.get("range"), ref.size_bytes)
    except delivery.DeliveryError:
        raise HTTPException(416, "Requested range not satisfiable",
                            headers={"Content-Range": f"bytes */{ref.size_bytes}"}) from None
    headers = _media_response_headers(ref, inline=inline, ticket=ticket)
    if window is None:
        headers["Content-Length"] = str(ref.size_bytes)
        return StreamingResponse(
            delivery.iter_bytes(ref.path, 0, ref.size_bytes),
            media_type=ref.media_type, headers=headers,
        )
    start, end = window
    headers["Content-Range"] = f"bytes {start}-{end}/{ref.size_bytes}"
    headers["Content-Length"] = str(end - start + 1)
    return StreamingResponse(
        delivery.iter_bytes(ref.path, start, end - start + 1),
        status_code=206, media_type=ref.media_type, headers=headers,
    )


@app.post("/v1/projects/{project_id}/deliverables/{job_id}/access-ticket/{artifact_id}",
          operation_id="createDeliverableAccessTicket")
def create_deliverable_access_ticket(
    project_id: str, job_id: str, artifact_id: str,
    ttl_seconds: int = 600,
    actor: Actor = Depends(require_roles(*READ_ROLES)), db: Session = Depends(db_session),
):
    """Mint a short-lived playback ticket for one video artifact.

    A ``<video src>`` request cannot carry an Authorization header, and the
    session bearer must never appear in a URL. The SPA calls this route (with
    its bearer), then points the element at ``.../preview/{artifact}?ticket=...``.
    The ticket is HMAC-signed, expires in minutes, names this exact artifact, and
    stops working as soon as the underlying session is revoked or expires.
    """
    project, role = _delivery_project(db, actor, project_id)
    job, ref, level = _delivery_artifact(
        db, actor, project.id, job_id, artifact_id, True, role)
    if ref.media_type not in delivery.PREVIEW_MEDIA_TYPES:
        raise HTTPException(415, "Only video artifacts can be previewed inline")
    issued = delivery.issue_media_ticket(
        project_id=project.id, job_id=job.id, artifact_id=ref.id,
        session_id=actor.session_id, ttl_seconds=ttl_seconds, root=ARTIFACT_ROOT)
    return {
        **issued,
        "url": f"/v1/projects/{project.id}/deliverables/{job.id}/preview/{ref.id}",
        "artifact_id": ref.id,
        "sha256": ref.sha256,
        "media_type": ref.media_type,
        "access": level,
    }


@app.get("/v1/projects/{project_id}/deliverables/{job_id}/artifacts/{artifact_id}",
         operation_id="downloadDeliverableArtifact")
def download_deliverable_artifact(
    project_id: str, job_id: str, artifact_id: str, request: Request,
    actor: Actor = Depends(require_roles(*READ_ROLES)), db: Session = Depends(db_session),
):
    """Authorized byte-identical download of one deliverable artifact.

    Authorization is the bearer session plus project membership. The artifact is
    resolved through the existing registry and must belong to *both* the given
    job and project; the returned bytes are verified against the registered
    SHA-256 before any of them are sent. Range requests stream the requested
    window; the whole file is never read into memory.
    """
    _project, role = _delivery_project(db, actor, project_id)
    _job, ref, _level = _delivery_artifact(
        db, actor, project_id, job_id, artifact_id, True, role)
    return _stream_artifact(ref, request)


def _optional_bearer(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        HTTPBearer(auto_error=False)),
) -> HTTPAuthorizationCredentials | None:
    """Pass the bearer through untouched; its absence must not raise here."""
    return credentials


def _optional_actor_or_ticket(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    db: Session = Depends(db_session),
) -> Actor:
    """The caller of a preview route: a real bearer session, or a ticket.

    A native ``<video>`` element cannot send an Authorization header, so the
    route also accepts a signed, artifact-scoped ``ticket`` query parameter. The
    ticket is re-authenticated here (its originating session must still be live)
    and then checked for project membership exactly like a bearer caller, so both
    paths converge before any artifact is resolved. A bearer that is sent but
    invalid is a 401, never a silent downgrade to ticket mode.

    The bearer is read through ``HTTPBearer(auto_error=False)`` rather than the
    shared actor dependency on purpose: that dependency rejects a request with no
    header, which is exactly what a ``<video>`` element sends. A present ticket
    is validated *first*, so an expired or forged playback URL can never be
    rescued by an otherwise valid session.
    """
    ticket = request.query_params.get("ticket", "")
    if ticket:
        return _ticket_actor(db, ticket)
    if credentials is not None:
        return get_current_actor(credentials, db)
    raise HTTPException(401, "Not authenticated")


def _playback_actor(request: Request, project_id: str, job_id: str, artifact_id: str,
                    actor: Actor, db: Session) -> tuple[Actor, str]:
    """Bind a playback ticket (if any) to the exact URL target it was minted for."""
    ticket = request.query_params.get("ticket", "")
    if not ticket:
        return actor, "session"
    claims = delivery.verify_media_ticket(
        ticket, project_id=project_id, job_id=job_id, artifact_id=artifact_id,
        root=ARTIFACT_ROOT)
    if actor.session_id is not None and actor.session_id != claims.session_id:
        raise delivery.DeliveryError("media_ticket_mismatch")
    return actor, "ticket"


@app.get("/v1/projects/{project_id}/deliverables/{job_id}/preview/{artifact_id}",
         operation_id="previewDeliverableVideo")
def preview_deliverable_video(
    project_id: str, job_id: str, artifact_id: str, request: Request,
    actor: Actor = Depends(_optional_actor_or_ticket),
    db: Session = Depends(db_session),
):
    """Inline playback of a completed video, honoring HTTP Range for seeking.

    Accepts either the bearer session or a signed ``ticket`` query parameter
    minted by ``access-ticket``. Same authorization and integrity rules as the
    download route; only the disposition and the MIME whitelist differ.
    """
    if not set(READ_ROLES).intersection(actor.roles):
        raise HTTPException(403, "Insufficient permissions")
    project, role = _delivery_project(db, actor, project_id)
    _job, ref, _level = _delivery_artifact(
        db, actor, project.id, job_id, artifact_id, True, role)
    if ref.media_type not in delivery.PREVIEW_MEDIA_TYPES:
        wanted = request.query_params.get("kind") or delivery.artifact_kind(
            ref.filename, ref.media_type)
        if wanted != "subtitles":
            raise HTTPException(415, "Only videos, and captions for a video preview, "
                                     "can be served inline")
        return _inline_text(ref)
    # ``verify_media_ticket`` runs a second time here (the dependency already did)
    # to bind the ticket to this exact URL target, not merely to a session.
    _actor, _method = _playback_actor(
        request, project_id, job_id, artifact_id, actor, db)
    return _stream_artifact(ref, request, inline=True,
                            ticket=request.query_params.get("ticket", ""))


def _inline_text(ref: delivery.ArtifactRef):
    """Serve a small caption file inline for the ``<track>`` element.

    Rendered as text, never as a download, and only for caption types; the
    body is bounded so a mislabelled artifact cannot stream arbitrary data.
    """
    if ref.size_bytes > 2 * 1024 * 1024:
        raise HTTPException(413, "Caption file is too large to preview")
    body = ref.path.read_bytes()
    if hashlib.sha256(body).hexdigest() != ref.sha256 or len(body) != ref.size_bytes:
        raise HTTPException(409, "Artifact integrity check failed")
    return Response(
        body,
        media_type="text/vtt" if ref.media_type == "text/vtt" else "text/plain",
        headers={
            "Content-Disposition": delivery.inline_disposition(ref.filename),
            "X-Content-SHA256": ref.sha256,
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@app.get("/v1/projects/{project_id}/deliverables/{job_id}/package",
         operation_id="downloadDeliverablePackage")
def download_deliverable_package(
    project_id: str, job_id: str,
    actor: Actor = Depends(require_roles(*READ_ROLES)), db: Session = Depends(db_session),
):
    """ZIP of the whole approved output: video, audio, captions, provenance.

    Only approved outputs are packaged - a pending review is not a product. The
    archive is written to a temporary file and streamed, so no package copy is
    kept on the artifact volume. Duplicate filenames are disambiguated and
    manifest.json records every entry's SHA-256.
    """
    project, _role = _delivery_project(db, actor, project_id)
    job = db.get(Job, job_id)
    if job is None or job.project_id != project.id:
        raise HTTPException(404, "Deliverable not found")
    artifacts = delivery.artifacts_for_job(db, job)
    try:
        level = delivery.delivery_level(job, artifacts, db, allow_review=False)
    except delivery.DeliveryError:
        raise HTTPException(409, "Only an approved output can be packaged") from None
    handle = tempfile.NamedTemporaryFile(prefix="oju-package-", suffix=".zip", delete=False)
    handle.close()
    temporary = Path(handle.name)
    try:
        try:
            manifest = delivery.write_package(db, job, temporary, ARTIFACT_ROOT)
        except delivery.DeliveryError as exc:
            code = exc.code
            if code == "package_too_large":
                raise HTTPException(413, "Package exceeds the delivery size limit") from None
            if code == "deliverable_integrity_failed":
                raise HTTPException(409, "Artifact integrity check failed") from None
            raise HTTPException(404, "Deliverable artifacts are unavailable") from None
        db.add(Audit(job_id=job.id, actor=actor.name, action=f"deliverable_package:{level}"))
        db.commit()
        size = temporary.stat().st_size
        headers = {
            "Content-Disposition": delivery.content_disposition(delivery.package_filename(db, job)),
            "Content-Length": str(size),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Manifest-SHA256": hashlib.sha256(
                json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
        }
        return StreamingResponse(
            _package_stream(temporary), media_type="application/zip", headers=headers,
        )
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _package_stream(path: Path):
    """Stream the finished ZIP, then delete it - success or client disconnect."""
    try:
        yield from delivery.iter_bytes(path, 0, path.stat().st_size)
    finally:
        path.unlink(missing_ok=True)


@app.post("/v1/jobs", response_model=JobResult, status_code=202, operation_id="submitVideoJob")
def create_job(
    payload: CreateJob,
    actor: Actor = Depends(require_roles("viewer", "producer", "administrator", "agent_service")),
    db: Session = Depends(db_session),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    reject_agent_service(actor)
    if payload.operation not in {"render_test", "wan22_t2v", "narrate_existing_video"}:
        raise HTTPException(422, "Unsupported job operation")
    if actor.user_id is not None:
        if not payload.project_id:
            raise HTTPException(422, "Project required for authenticated job submission")
        require_project_role(db, actor, payload.project_id, {"owner", "editor"})
    elif not {"producer", "administrator"} & set(actor.roles):
        raise HTTPException(403, "Insufficient permissions")
    if payload.operation == "wan22_t2v" and not get_settings().comfyui_enabled:
        raise HTTPException(503, "ComfyUI generation is disabled")
    if payload.operation == "wan22_t2v" and not payload.prompt.strip():
        raise HTTPException(422, "Prompt required for AI generation")
    if payload.operation == "wan22_t2v" and not payload.project_id:
        raise HTTPException(422, "Project required for AI generation")
    if idempotency_key is not None and not 1 <= len(idempotency_key) <= 128:
        raise HTTPException(422, "Invalid Idempotency-Key")
    if payload.media_id and not payload.project_id:
        raise HTTPException(422, "Project required for media jobs")
    if payload.project_id:
        _owned_project(db, payload.project_id, actor)
    if payload.media_id:
        media = db.get(MediaAsset, payload.media_id)
        if media is None or media.project_id != payload.project_id:
            raise HTTPException(404, "Media not found")
        if payload.operation == "narrate_existing_video" and not media.media_type.startswith("video/"):
            raise HTTPException(422, "Narration requires an uploaded source video")
    if payload.operation == "narrate_existing_video":
        raise HTTPException(
            422,
            "Use /v1/projects/{project_id}/narrations for analysis and explicit script approval "
            "before synthesis. Direct narration job submission is unsupported. "
            "No job or derived video was created; Wan is not a narration fallback.",
        )
    spec = payload.model_dump(exclude={"project_id", "media_id"})
    if idempotency_key:
        existing = db.scalar(
            select(Job).where(
                Job.owner == actor.name,
                Job.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if not _same_job_request(existing, payload, spec):
                raise HTTPException(409, "Idempotency-Key already used for a different request")
            return _job_result(existing, actor)
    job = Job(
        id=str(uuid.uuid4()),
        owner=actor.name,
        owner_principal_kind="user" if actor.user_id is not None else "service",
        owner_principal_id=actor.user_id if actor.user_id is not None else actor.name,
        operation=payload.operation,
        project_id=payload.project_id,
        media_id=payload.media_id,
        status="dispatch_pending",
        spec=spec,
        idempotency_key=idempotency_key,
    )
    try:
        db.add(job)
        db.flush()
        db.add(DispatchOutbox(job_id=job.id, status="pending"))
        db.add(Audit(job_id=job.id, actor=actor.name, action="dispatch_pending"))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = None
        if idempotency_key:
            existing = db.scalar(
                select(Job).where(
                    Job.owner == actor.name,
                    Job.idempotency_key == idempotency_key,
                )
            )
        if existing is not None:
            if _same_job_request(existing, payload, spec):
                return _job_result(existing, actor)
            raise HTTPException(
                409, "Idempotency-Key already used for a different request"
            ) from exc
        raise HTTPException(409, "Job could not be created") from exc
    dispatch_outbox(job.id)
    db.refresh(job)
    return _job_result(job, actor)


@app.get("/v1/jobs/{job_id}", response_model=JobResult, operation_id="getVideoJob")
def get_job(
    job_id: str,
    actor: Actor = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(db_session),
):
    return _job_result(owned_job(db, job_id, actor), actor, db)


@app.get("/v1/jobs/{job_id}/reviews", response_model=list[ReviewResult], operation_id="listJobReviews")
def get_reviews(
    job_id: str,
    after_version: int = Query(default=0, ge=0, le=2**31 - 1),
    limit: int = Query(default=50, ge=1, le=100),
    actor: Actor = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(db_session),
):
    owned_job(db, job_id, actor)
    return db.scalars(select(Review).where(
        Review.job_id == job_id, Review.version > after_version,
    ).order_by(Review.version).limit(limit)).all()


@app.post("/v1/jobs/{job_id}/review", response_model=JobResult, operation_id="reviewJobArtifact")
def review_job(
    job_id: str,
    payload: ReviewDecision,
    actor: Actor = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(db_session),
):
    job = owned_job(db, job_id, actor)
    if actor.user_id is not None:
        require_project_role(db, actor, job.project_id, {"owner", "reviewer"})
    elif not {"reviewer", "administrator"} & set(actor.roles):
        raise HTTPException(403, "Insufficient permissions")
    if not get_settings().review_workflow_enabled:
        raise HTTPException(503, "Review workflow disabled; history is preserved")
    return _job_result(decide(db, job, actor, payload), actor)
@app.post(
    "/v1/jobs/{job_id}/retry",
    response_model=JobResult,
    status_code=202,
    operation_id="retryVideoJobDispatch",
)
def retry_job(
    job_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    original = db.execute(
        select(Job).where(Job.id == job_id).with_for_update()
    ).scalar_one_or_none()
    if not original or original.owner != actor.name:
        raise HTTPException(404, "Job not found")
    if actor.user_id is not None:
        require_project_role(db, actor, original.project_id, {"owner", "editor"})
    elif not {"producer", "administrator", "agent_service"} & set(actor.roles):
        raise HTTPException(403, "Insufficient permissions")
    if original.operation == "audio_workflow":
        raise HTTPException(409, "Use the project-scoped workflow retry endpoint")
    if original.operation == "narrate_existing_video":
        raise HTTPException(409, "Use the project-scoped narration retry endpoint")
    if original.operation == "wan22_t2v" and not get_settings().comfyui_enabled:
        raise HTTPException(503, "ComfyUI generation is disabled")
    if original.status == "dispatch_pending":
        outbox = db.get(DispatchOutbox, job_id)
        if outbox is None:
            raise HTTPException(409, "Dispatch intent is unavailable")
        outbox.status = "pending"
        outbox.available_at = datetime.now(UTC)
        outbox.lease_expires_at = None
        db.add(
            Audit(
                job_id=original.id,
                actor=actor.name,
                action="dispatch_retry_requested",
            )
        )
        db.commit()
        dispatch_outbox(original.id)
        db.refresh(original)
        return _job_result(original, actor)
    if original.status != "failed":
        raise HTTPException(409, "Only dispatch-pending or failed jobs can be retried")

    if not isinstance(original.spec, dict):
        raise HTTPException(409, "Retry history is invalid")
    root_id = original.spec.get("_retry_root")
    if root_id is None:
        root = original
        while root.retry_of_job_id:
            parent = db.get(Job, root.retry_of_job_id)
            if parent is None or parent.owner != actor.name:
                raise HTTPException(409, "Retry history is invalid")
            root = parent
        root_id = root.id
    if not isinstance(root_id, str):
        raise HTTPException(409, "Retry history is invalid")
    root = db.execute(
        select(Job).where(Job.id == root_id).with_for_update()
    ).scalar_one_or_none()
    if not root or root.owner != actor.name:
        raise HTTPException(409, "Retry history is invalid")
    retry_count = db.query(Audit).filter_by(
        job_id=root_id, action="retry_requested"
    ).count()
    if retry_count >= 3:
        raise HTTPException(409, "Retry limit reached")

    retry = Job(
        id=str(uuid.uuid4()),
        owner=original.owner,
        owner_principal_kind=original.owner_principal_kind,
        owner_principal_id=original.owner_principal_id,
        project_id=original.project_id,
        media_id=original.media_id,
        retry_of_job_id=original.id,
        operation=original.operation,
        status="dispatch_pending",
        spec={**original.spec, "_retry_root": root_id, "_retry_of": original.id},
    )
    try:
        db.add(retry)
        db.flush()
        db.add(DispatchOutbox(job_id=retry.id, status="pending"))
        db.add(Audit(job_id=root_id, actor=actor.name, action="retry_requested"))
        db.add(Audit(job_id=retry.id, actor=actor.name, action="retry_created"))
        db.add(Audit(job_id=retry.id, actor=actor.name, action=f"retry_of:{original.id}"))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Job retry has already been created") from exc
    dispatch_outbox(retry.id)
    db.refresh(retry)
    return _job_result(retry, actor)


@app.get(
    "/v1/jobs/{job_id}/artifact",
    operation_id="getVideoArtifact",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "video/mp4": {
                    "schema": {"type": "string", "format": "binary"},
                }
            }
        }
    },
)
def get_artifact(
    job_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "publisher", "auditor", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    job = owned_job(db, job_id, actor)
    if job.status != "awaiting_review" or not job.artifact:
        raise HTTPException(404, "Artifact not found")
    relative = Path(job.artifact)
    valid_path = (
        not relative.is_absolute()
        and relative.parts
        and all(part not in {"", ".", ".."} for part in relative.parts)
        and relative.parts[0] == job.id
    )
    if job.operation == "wan22_t2v":
        valid_path = valid_path and relative.parts == (job.id, "generated.mp4")
    elif job.operation == "render_test":
        valid_path = valid_path and relative.parts == (job.id, "test.mp4")
    elif job.operation == "render_timeline_v1":
        valid_path = (
            valid_path
            and len(relative.parts) == 4
            and relative.parts[1] == "inputs"
            and re.fullmatch(r"render-[A-Za-z0-9_-]+", relative.parts[2]) is not None
            and relative.parts[3] == "output.mp4"
        )
    else:
        valid_path = False
    if not valid_path:
        raise HTTPException(404, "Artifact not found")
    try:
        root = ARTIFACT_ROOT.resolve(strict=True)
        job_dir = root / job.id
        artifact = root.joinpath(*relative.parts)
        candidates = [
            job_dir,
            *[root.joinpath(*relative.parts[:index])
              for index in range(2, len(relative.parts) + 1)],
        ]
        if (any(path.is_symlink() for path in candidates)
                or not artifact.is_file()
                or not 0 < artifact.stat().st_size <= 512 * 1024 * 1024):
            raise OSError
        artifact.resolve(strict=True).relative_to(job_dir.resolve(strict=True))
    except (OSError, ValueError):
        raise HTTPException(404, "Artifact not found") from None
    if job.artifact_sha256:
        digest = hashlib.sha256()
        with artifact.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != job.artifact_sha256:
            raise HTTPException(409, "Artifact integrity check failed")
    db.add(Audit(job_id=job.id, actor=actor.name, action="artifact_downloaded"))
    db.commit()
    return FileResponse(artifact, media_type="video/mp4", filename="video.mp4",
                        headers={"X-Content-SHA256": job.artifact_sha256} if job.artifact_sha256 else {})


@app.post(
    "/v1/jobs/{job_id}/cancel",
    response_model=JobResult,
    operation_id="cancelVideoJob",
)
def cancel_job(
    job_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "administrator", "agent_service")),
    db: Session = Depends(db_session),
):
    job = owned_job(db, job_id, actor)
    if actor.user_id is not None:
        require_project_role(db, actor, job.project_id, {"owner", "editor"})
    elif not {"producer", "administrator", "agent_service"} & set(actor.roles):
        raise HTTPException(403, "Insufficient permissions")
    for _ in range(3):
        db.refresh(job)
        if job.status in {
            "awaiting_review",
            "submitted_to_comfyui",
            "failed",
            "cancelled",
        }:
            raise HTTPException(409, "Job can no longer be cancelled")
        if job.status == "cancel_requested":
            return _job_result(job, actor)
        if job.status == "running":
            target_status = "cancel_requested"
        elif job.status in {"dispatch_pending", "queued"}:
            target_status = "cancelled"
        else:
            raise HTTPException(409, "Job can no longer be cancelled")
        if transition(db, job, target_status, actor.name):
            break
    else:
        raise HTTPException(409, "Job changed while cancellation was requested")
    if job.status == "cancelled":
        db.execute(
            update(DispatchOutbox)
            .where(
                DispatchOutbox.job_id == job_id,
                DispatchOutbox.status.in_(("pending", "dispatching")),
            )
            .values(status="cancelled", lease_expires_at=None)
        )
        db.commit()
    return _job_result(job, actor)


def _job_result(
    job: Job, actor: Actor | None = None, db: Session | None = None
) -> JobResult:
    settings = get_settings()
    roles = set(actor.roles) if actor is not None else set()
    if actor is not None and actor.user_id is not None and db is not None and job.project_id:
        project_role = db.scalar(
            select(ProjectMembership.role).where(
                ProjectMembership.project_id == job.project_id,
                ProjectMembership.user_id == actor.user_id,
            )
        )
        can_review = project_role in {"owner", "reviewer"}
    else:
        can_review = bool({"reviewer", "administrator"} & roles)
    project_artifact_id = None
    if job.operation == "narrate_existing_video":
        project_artifact_id = job.artifact_id
    elif job.operation == "wan22_t2v" and db is not None:
        project_artifact_id = db.scalar(
            select(WorkflowArtifact.id).where(WorkflowArtifact.job_id == job.id)
        )
    return JobResult(
        id=job.id,
        operation=job.operation,
        project_id=job.project_id,
        media_id=job.media_id,
        status=job.status,
        artifact=_artifact_url(job),
        project_artifact_id=project_artifact_id,
        error=job.error,
        dispatch_attempts=job.dispatch_attempts,
        dispatch_error=job.dispatch_error,
        review_version=job.review_version,
        review_enabled=settings.review_workflow_enabled,
        can_review=(
            settings.review_workflow_enabled
            and eligible(job)
            and can_review
        ),
        review_artifact=(
            ArtifactIdentity(id=job.artifact_id, sha256=job.artifact_sha256)
            if job.artifact_id and job.artifact_sha256
            else None
        ),
    )


def _same_job_request(job: Job, payload: CreateJob, spec: dict) -> bool:
    existing_spec = dict(job.spec)
    existing_spec.setdefault("negative_prompt", "")
    return (
        job.project_id == payload.project_id
        and job.media_id == payload.media_id
        and existing_spec == spec
    )


@app.get("/v1/models", operation_id="listVideoModels")
def get_models(
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "publisher", "auditor", "administrator", "agent_service"))
):
    status_value = "configured" if get_settings().comfyui_enabled else "disabled"
    return {"models": [{"id": "wan22-ti2v-5b", "operation": "wan22_t2v", "status": status_value}]}


def _narration_row(db, actor, project_id, narration_id, edit=False):
    if edit:
        require_project_role(db, actor, project_id, {"owner", "editor"})
    else:
        _owned_project(db, project_id, actor)
    row = db.scalar(select(Narration).where(
        Narration.id == narration_id, Narration.project_id == project_id,
    ).with_for_update())
    if row is None:
        raise HTTPException(404, "Narration not found")
    job = db.get(Job, row.job_id)
    if job is None:
        raise HTTPException(409, "Narration job identity is unavailable")
    if job.status == "cancelled" or (job.status == "failed" and row.stage in {
        "queued", "transcribing", "analyzing_scenes", "drafting_script",
        "synthesizing_audio", "mixing_audio", "verifying_artifact", "awaiting_review",
    }):
        row.stage = job.status
        if row.error is None:
            row.error = job.error
    return row


def _narration_result(db, row):
    revision = db.scalar(select(NarrationRevision).where(
        NarrationRevision.narration_id == row.id,
        NarrationRevision.revision == row.revision,
    ))
    artifacts = db.execute(
        select(WorkflowArtifact, Job.spec).join(Job, WorkflowArtifact.job_id == Job.id).where(
            WorkflowArtifact.project_id == row.project_id,
            Job.spec["narration_id"].as_string() == row.id,
        )
    ).all()
    return {
        "id": row.id, "project_id": row.project_id, "media_id": row.media_id,
        "job_id": row.job_id, "stage": row.stage, "error": row.error,
        "revision": row.revision, "approved_revision": row.approved_revision,
        "script": revision.script if revision else [], "analysis": row.analysis,
        "options": row.options,
        "timing": _narration_timing(db, row, revision),
        "artifacts": [{"id": item.id, "job_id": item.job_id, "filename": item.filename,
                       "media_type": item.media_type, "sha256": item.sha256,
                       "size_bytes": item.size_bytes,
                       "script_revision": spec.get("revision", 0)} for item, spec in artifacts],
    }


def _narration_timing(db, row, revision) -> dict | None:
    """Predicted vs measured narration duration, so a mismatch is visible early.

    ``predicted`` is the script's own words-per-minute estimate (what the author
    drew). ``measured`` comes from the last synthesis and is the only value that
    describes real audio. The difference is what the operator must reconcile
    before approving a render.
    """
    script = revision.script if revision else []
    if not script:
        return None
    rate = int((row.options or {}).get("rate") or 160)
    predicted_ms = sum(int(item.get("estimated_ms") or 0) for item in script)
    if predicted_ms <= 0:
        predicted_ms = int(round(sum(
            narration_media.speech_seconds(item.get("text") or "", rate)
            for item in script) * 1000))
    duration = (row.analysis or {}).get("media", {}).get("format", {}).get("duration")
    return {
        "predicted_seconds": round(predicted_ms / 1000, 3),
        "timeline_seconds": round(float(duration), 3) if duration else None,
        "measured": _measured_timing(db, row),
    }


def _measured_timing(db, row) -> dict | None:
    """Coverage recorded by the most recent completed render of this narration.

    Read from the job's ``provenance.json`` (the render's own record), never from
    the in-process synthesis cache, and never assumed when it is absent.
    """
    artifact = db.execute(
        select(WorkflowArtifact).join(Job, WorkflowArtifact.job_id == Job.id).where(
            WorkflowArtifact.project_id == row.project_id,
            WorkflowArtifact.filename == "provenance.json",
            Job.spec["narration_id"].as_string() == row.id,
        ).order_by(WorkflowArtifact.created_at.desc())
    ).scalars().first()
    if artifact is None:
        return None
    try:
        path = private_file(ARTIFACT_ROOT, artifact.relative_path)
        if path.stat().st_size != artifact.size_bytes or path.stat().st_size > 262144:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, OSError):
        return None
    tts = data.get("tts") if isinstance(data, dict) else None
    if not isinstance(tts, dict):
        return None
    return {
        "provider": tts.get("provider"),
        "voice": tts.get("voice"),
        "audio_duration_seconds": tts.get("audio_duration_seconds"),
        "timeline_seconds": tts.get("timeline_seconds"),
        "coverage": tts.get("coverage"),
    }


def _new_narration_job(db, actor, row, phase, attempt=0):
    job = Job(
        id=str(uuid.uuid4()), owner=actor.name, owner_principal_kind="user",
        owner_principal_id=actor.user_id, project_id=row.project_id, media_id=row.media_id,
        operation="narrate_existing_video", status="dispatch_pending",
        spec={"narration_id": row.id, "phase": phase, "revision": row.revision, "attempt": attempt},
    )
    db.add(job)
    db.flush()
    db.add(DispatchOutbox(job_id=job.id, status="pending"))
    db.add(Audit(job_id=job.id, actor=actor.name, action="dispatch_pending"))
    row.job_id = job.id
    row.stage = "queued"
    row.error = None
    return job


@app.post("/v1/projects/{project_id}/narrations", status_code=202)
def start_narration(
    project_id: str, payload: NarrationStart,
    actor: Actor = Depends(require_roles("viewer")),
    db: Session = Depends(db_session),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
):
    require_project_role(db, actor, project_id, {"owner", "editor"})
    try:
        options = narration_media.NarrationOptions.model_validate(payload.options).model_dump()
    except ValueError as exc:
        raise HTTPException(422, "Invalid narration options") from exc
    asset = db.get(MediaAsset, payload.media_id)
    if asset is None or asset.project_id != project_id:
        raise HTTPException(404, "Source media not found")
    if not asset.media_type.startswith("video/") or asset.size_bytes > 512 * 1024 * 1024:
        raise HTTPException(422, "A bounded uploaded source video is required")
    existing = db.scalar(select(Job).where(
        Job.owner == actor.name, Job.idempotency_key == idempotency_key,
    ))
    if existing:
        row = db.get(Narration, existing.spec.get("narration_id"))
        if (not row or row.project_id != project_id or row.media_id != asset.id
                or existing.spec.get("request_options") != options):
            raise HTTPException(409, "Idempotency-Key belongs to a different request")
        return _narration_result(db, row)
    row = Narration(id=str(uuid.uuid4()), project_id=project_id, media_id=asset.id,
                    source_sha256=asset.sha256, revision=0, options=options, analysis={})
    job = _new_narration_job(db, actor, row, "analysis")
    job.spec = {**job.spec, "request_options": options}
    job.idempotency_key = idempotency_key
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Duplicate narration request; reload the existing request") from exc
    dispatch_outbox(job.id)
    return _narration_result(db, row)


@app.get("/v1/projects/{project_id}/narrations")
def list_narrations(
    project_id: str,
    actor: Actor = Depends(require_roles(*READ_ROLES)), db: Session = Depends(db_session),
):
    _owned_project(db, project_id, actor)
    rows = db.scalars(select(Narration).where(
        Narration.project_id == project_id,
    )).all()
    result = []
    for row in rows:
        media = db.get(MediaAsset, row.media_id) if row.media_id else None
        result.append({
            "id": row.id, "media_id": row.media_id,
            "media_filename": media.filename if media else None,
            "job_id": row.job_id, "stage": row.stage, "error": row.error,
            "revision": row.revision, "approved_revision": row.approved_revision,
            "workflow": (row.options or {}).get("workflow", "narration"),
            "render_profile": (row.options or {}).get("render_profile", "source_passthrough"),
            "has_approved_script": bool(row.approved_revision and row.approved_revision == row.revision),
        })
    return result


@app.get("/v1/projects/{project_id}/narrations/{narration_id}")
def get_narration(
    project_id: str, narration_id: str,
    actor: Actor = Depends(require_roles(*READ_ROLES)), db: Session = Depends(db_session),
):
    return _narration_result(db, _narration_row(db, actor, project_id, narration_id))


@app.post("/v1/projects/{project_id}/narrations/{narration_id}/procedure-review")
def review_training_procedure(
    project_id: str, narration_id: str, payload: ProcedureReview,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    require_project_role(db, actor, project_id, {"owner", "editor", "reviewer"})
    row = _narration_row(db, actor, project_id, narration_id)
    if (row.options.get("workflow") != "silent_training"
            or row.stage != "awaiting_procedure_review"
            or row.revision != payload.expected_revision):
        raise HTTPException(409, "Procedure is no longer awaiting review")
    procedure = row.analysis["procedure"]
    history = procedure.get("review_history", [])
    if len(history) >= 20:
        raise HTTPException(409, "Procedure review history limit reached")
    try:
        steps = validate_procedure(
            payload.steps, {frame["id"] for frame in row.analysis["scenes"]},
            round(float(row.analysis["media"]["format"]["duration"]) * 1000),
            approved=True,
        )
        original = procedure["steps"]
        protected = ("id", "start_ms", "end_ms", "evidence", "uncertainty")
        if len(steps) != len(original) or any(
            any(step[key] != source[key] for key in protected)
            for step, source in zip(steps, original)
        ):
            raise ValueError("procedure_evidence_changed")
    except ValueError as exc:
        raise HTTPException(422, "Review every step and preserve its evidence and timing") from exc
    approved_at = datetime.now(UTC).isoformat()
    row.analysis = {
        **row.analysis,
        "procedure": {
            **procedure, "status": "approved", "steps": steps,
            "approved_by": actor.user_id, "approved_at": approved_at,
            "comment": payload.comment,
            "review_history": [*history, {
                "revision": row.revision + 1, "evidence_version": procedure["evidence_version"],
                "reviewed_by": actor.user_id, "reviewed_at": approved_at,
                "comment": payload.comment, "steps": steps,
            }],
        },
    }
    row.revision += 1
    row.approved_revision = None
    row.stage = "evidence_approved"
    db.add(Audit(job_id=row.job_id, actor=actor.name, action=f"procedure_approved:{row.revision}"))
    db.commit()
    return _narration_result(db, row)


@app.post("/v1/projects/{project_id}/narrations/{narration_id}/training-draft", status_code=202)
def generate_training_draft(
    project_id: str, narration_id: str, payload: TrainingDraftRequest,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id, True)
    if (row.options.get("workflow") != "silent_training"
            or row.stage not in {"evidence_approved", "script_rejected"}
            or row.revision != payload.expected_revision
            or row.analysis.get("procedure", {}).get("status") != "approved"):
        raise HTTPException(409, "Approve the current evidence before generating a training draft")
    status = training_text_status()
    if status.get("status") in {"disabled", "unconfigured", "unavailable"}:
        raise HTTPException(503, status.get("reason") or "training_text_unavailable")
    job = _new_narration_job(db, actor, row, "training_draft")
    job.spec = {**job.spec, "training": payload.model_dump(exclude={"expected_revision"})}
    db.commit()
    dispatch_outbox(job.id)
    return _narration_result(db, row)


@app.get("/v1/projects/{project_id}/narrations/{narration_id}/training-agent")
def training_agent_status(
    project_id: str, narration_id: str,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id)
    module = row.analysis.get("training_module", {})
    return training_text_status(module.get("provider"))


@app.post("/v1/projects/{project_id}/narrations/{narration_id}/procedure-reopen")
def reopen_training_procedure(
    project_id: str, narration_id: str, payload: TrainingDraftRequest,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    require_project_role(db, actor, project_id, {"owner", "editor", "reviewer"})
    row = _narration_row(db, actor, project_id, narration_id)
    if (row.options.get("workflow") != "silent_training"
            or row.stage not in {"evidence_approved", "awaiting_script_approval",
                                 "script_approved", "script_rejected", "awaiting_review"}
            or row.revision != payload.expected_revision):
        raise HTTPException(409, "Procedure cannot be reopened at this revision")
    procedure = row.analysis["procedure"]
    row.analysis = {
        **{
            key: value for key, value in row.analysis.items()
            if key not in {"training_module", "training_generation_diagnostics"}
        },
        "procedure": {
            "contract_version": procedure["contract_version"], "status": "pending",
            "evidence_version": procedure["evidence_version"],
            "review_history": procedure.get("review_history", []),
            "steps": [{**step, "decision": "pending"} for step in procedure["steps"]],
        },
    }
    row.revision += 1
    row.approved_revision = None
    row.stage = "awaiting_procedure_review"
    db.add(Audit(job_id=row.job_id, actor=actor.name, action=f"procedure_reopened:{row.revision}"))
    db.commit()
    return _narration_result(db, row)


@app.put("/v1/projects/{project_id}/narrations/{narration_id}/training-draft")
def edit_training_draft(
    project_id: str, narration_id: str, payload: TrainingDraftEdit,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id, True)
    if (row.options.get("workflow") != "silent_training"
            or row.stage not in {"awaiting_script_approval", "script_approved", "script_rejected"}
            or row.revision != payload.expected_revision
            or row.analysis.get("procedure", {}).get("status") != "approved"
            or "training_module" not in row.analysis):
        raise HTTPException(409, "Training draft is not editable at this revision")
    try:
        steps = row.analysis["procedure"]["steps"]
        allowed = {ref for step in steps if step["decision"] == "accepted" for ref in step["evidence"]}
        duration = round(float(row.analysis["media"]["format"]["duration"]) * 1000)
        draft = validate_training_draft(payload.draft.model_dump(), allowed, duration, steps)
        script = narration_media.validate_script(draft_script(draft), duration)
        validate_script_evidence(script, steps)
    except ValueError as exc:
        raise HTTPException(422, "Invalid training draft, evidence, or timing") from exc
    module = {**row.analysis["training_module"], "draft": draft.model_dump()}
    if module.get("provenance"):
        procedure = row.analysis["procedure"]
        module["provenance"] = update_training_provenance(
            module["provenance"],
            draft,
            module["provider"],
            row.analysis["scenes"],
            row.source_sha256,
            approved_procedure_revision(procedure),
            actor.user_id,
        )
    module.pop("approved_sha256", None)
    row.analysis = {**row.analysis, "training_module": module}
    row.revision += 1
    row.approved_revision = None
    row.stage = "awaiting_script_approval"
    row.error = None
    db.add(NarrationRevision(id=str(uuid.uuid4()), narration_id=row.id, revision=row.revision,
                             script=script, editor_id=actor.user_id))
    db.add(Audit(job_id=row.job_id, actor=actor.name, action=f"training_revision:{row.revision}"))
    db.commit()
    return _narration_result(db, row)


@app.put("/v1/projects/{project_id}/narrations/{narration_id}/script")
def edit_narration(
    project_id: str, narration_id: str, payload: NarrationEdit,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id, True)
    if row.stage not in {"awaiting_script_approval", "script_approved", "script_rejected", "failed", "awaiting_review"} or not row.analysis:
        raise HTTPException(409, "Narration is not editable during processing")
    if row.revision != payload.expected_revision:
        raise HTTPException(409, "Script revision changed; reload before editing")
    try:
        script = narration_media.validate_script(payload.segments, round(
            float(row.analysis["media"]["format"]["duration"]) * 1000))
        evidence = {"manual"} | {item["id"] for item in row.analysis["scenes"]} | {
            item["id"] for item in row.analysis["transcript"]["segments"]}
        if any(set(item["evidence"]) - evidence for item in script):
            raise ValueError("Invalid evidence reference")
        if row.options.get("workflow") == "silent_training":
            validate_script_evidence(script, row.analysis["procedure"]["steps"])
            module = row.analysis.get("training_module")
            if not module:
                raise ValueError("training_draft_required")
            updated_draft = {
                **module["draft"], "script": [{
                    "id": item["id"], "start_ms": item["start_ms"], "end_ms": item["end_ms"],
                    "text": item["text"], "evidence": item["evidence"],
                    "kind": "evidence" if item["evidence"] else "supplemental",
                } for item in script],
            }
            steps = row.analysis["procedure"]["steps"]
            allowed = {ref for step in steps if step["decision"] == "accepted" for ref in step["evidence"]}
            draft = validate_training_draft(updated_draft, allowed, round(
                float(row.analysis["media"]["format"]["duration"]) * 1000), steps)
    except ValueError as exc:
        raise HTTPException(422, "Invalid script timing, text, or evidence references") from exc
    if row.options.get("workflow") == "silent_training":
        updated_module = {**module, "draft": draft.model_dump()}
        if module.get("provenance"):
            updated_module["provenance"] = update_training_provenance(
                module["provenance"],
                draft,
                module["provider"],
                row.analysis["scenes"],
                row.source_sha256,
                approved_procedure_revision(row.analysis["procedure"]),
                actor.user_id,
            )
        updated_module.pop("approved_sha256", None)
        row.analysis = {**row.analysis, "training_module": updated_module}
    row.revision += 1
    row.approved_revision = None
    row.stage = "awaiting_script_approval"
    row.error = None
    db.add(NarrationRevision(id=str(uuid.uuid4()), narration_id=row.id, revision=row.revision,
                             script=script, editor_id=actor.user_id))
    db.add(Audit(job_id=row.job_id, actor=actor.name, action=f"script_revision:{row.revision}"))
    db.commit()
    return _narration_result(db, row)


@app.post("/v1/projects/{project_id}/narrations/{narration_id}/approval")
def approve_narration(
    project_id: str, narration_id: str, payload: NarrationApproval,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id)
    allowed = {"owner", "editor", "reviewer"} if row.options.get("workflow") == "silent_training" else {"owner", "editor"}
    require_project_role(db, actor, project_id, allowed)
    if row.stage != "awaiting_script_approval" or row.revision != payload.expected_revision:
        raise HTTPException(409, "Script revision is no longer awaiting approval")
    revision = db.scalar(select(NarrationRevision).where(
        NarrationRevision.narration_id == row.id, NarrationRevision.revision == row.revision))
    if not revision or not any(item["text"].strip() for item in revision.script):
        raise HTTPException(422, "Author at least one narration segment before approval")
    self_review = None
    if revision.editor_id == actor.user_id:
        # The requester is also the editor of this revision: AGENTS.md S9 requires
        # a different reviewer unless the explicit development policy allows it.
        self_review = dev_self_review_policy(db, actor, project_id, row)
        if self_review is None:
            raise HTTPException(403, "The reviewer must differ from the requester")
    if payload.decision == "approved":
        if row.options.get("workflow") == "silent_training":
            module = row.analysis.get("training_module")
            procedure = row.analysis.get("procedure", {})
            if not module or procedure.get("status") != "approved":
                raise HTTPException(409, "Approved evidence and a complete training draft are required")
            try:
                steps = procedure["steps"]
                allowed = {ref for step in steps if step["decision"] == "accepted" for ref in step["evidence"]}
                draft = validate_training_draft(module["draft"], allowed, round(
                    float(row.analysis["media"]["format"]["duration"]) * 1000), steps)
                validate_script_evidence(revision.script, steps)
                if not draft_matches_script(draft, revision.script):
                    raise ValueError("draft_script_mismatch")
                if module.get("contract_version") == 2:
                    validate_training_provenance(
                        module["provenance"],
                        draft,
                        module["provider"],
                        row.analysis["scenes"],
                        row.source_sha256,
                        approved_procedure_revision(procedure),
                    )
            except ValueError as exc:
                raise HTTPException(422, "Training draft and script must match approved evidence") from exc
            provenance = module.get("provenance")
            if module.get("contract_version") == 2:
                provenance = {
                    **provenance,
                    "review_status": "human_approved",
                    "human_approved_by": actor.user_id,
                    "human_approved_at": datetime.now(UTC).isoformat(),
                    "elements": [
                        {**item, "review_status": "human_approved"}
                        for item in provenance["elements"]
                    ],
                }
            row.analysis = {**row.analysis, "training_module": {
                **module, "provenance": provenance,
                "approved_sha256": draft_digest(draft.model_dump()),
            }}
        revision.approved_by = actor.user_id
        revision.approved_at = datetime.now(UTC)
        row.approved_revision = row.revision
        row.stage = "script_approved"
    else:
        row.approved_revision = None
        row.stage = "script_rejected"
    action = f"script_{payload.decision}:{row.revision}"
    if self_review is not None:
        action = f"{action}:development_self_review"
        row.analysis = {
            **row.analysis,
            "review_provenance": [
                *row.analysis.get("review_provenance", []),
                {
                    **self_review,
                    "revision": row.revision,
                    "decision": payload.decision,
                    "at": datetime.now(UTC).isoformat(),
                },
            ],
        }
    db.add(Audit(job_id=row.job_id, actor=actor.name, action=action))
    db.commit()
    return _narration_result(db, row)


@app.post("/v1/projects/{project_id}/narrations/{narration_id}/render", status_code=202)
def render_narration(
    project_id: str, narration_id: str, payload: NarrationOptionsInput,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id, True)
    if row.stage != "script_approved" or row.approved_revision != payload.expected_revision:
        raise HTTPException(409, "Approve the current script before synthesis")
    if payload.render_annotations:
        module = row.analysis.get("training_module", {})
        annotations = module.get("draft", {}).get("annotations", [])
        if row.options.get("workflow") != "silent_training" or not 1 <= len(annotations) <= 20:
            raise HTTPException(422, "Annotated rendering requires 1 to 20 reviewed training annotations")
    try:
        row.options = narration_media.NarrationOptions.model_validate({
            **row.options, **payload.model_dump(exclude={"expected_revision"}),
        }).model_dump()
    except ValueError as exc:
        raise HTTPException(422, "Invalid voice/audio settings") from exc
    job = _new_narration_job(db, actor, row, "render")
    db.commit()
    dispatch_outbox(job.id)
    return _narration_result(db, row)


@app.post("/v1/projects/{project_id}/narrations/{narration_id}/voice-preview", status_code=202)
def preview_narration_voice(
    project_id: str, narration_id: str, payload: NarrationOptionsInput,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id, True)
    if row.stage not in {"awaiting_script_approval", "script_approved"} or row.revision != payload.expected_revision:
        raise HTTPException(409, "Voice preview requires a current draft")
    return_stage = row.stage
    row.options = {**row.options, **_speech_option_patch(payload)}
    job = _new_narration_job(db, actor, row, "voice_preview")
    job.spec = {**job.spec, "return_stage": return_stage}
    db.commit()
    dispatch_outbox(job.id)
    return _narration_result(db, row)


def _speech_option_patch(payload: "NarrationOptionsInput") -> dict:
    """Persist exactly the speech controls the selection implies.

    Validated against the *resolved* catalog here, before any job is created, so
    an unavailable provider or unknown voice is a 422 rather than a worker
    failure. Unsupported controls are dropped rather than stored, matching the
    provider contract (``build_request``) used at render time.
    """
    provider = payload.tts_provider
    voice = payload.voice if provider == "espeak_ng" else payload.tts_voice
    snapshot = speech_providers.catalog()
    try:
        definition = speech_providers.resolve_selection(snapshot, provider, voice)
        speech_providers.build_request(
            definition, voice, "selection validated", rate=payload.rate,
            language="en", expressiveness=payload.tts_expressiveness,
            pronunciation=[speech_providers.PronunciationEdit(**item)
                           for item in payload.tts_pronunciation],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc) or "invalid_speech_selection") from exc
    patch = {
        "tts_provider": provider,
        "tts_model": definition.model,
        "tts_model_revision": definition.model_revision,
        "tts_voice": voice,
        "tts_expressiveness": (payload.tts_expressiveness
                               if definition.supports_expressiveness else None),
        "tts_pronunciation": list(payload.tts_pronunciation),
        "rate": payload.rate,
        "intentional_silence": payload.intentional_silence,
    }
    if provider == "espeak_ng":
        patch["voice"] = voice
    return patch


@app.get("/v1/speech/voices", operation_id="listSpeechVoices")
def list_speech_voices(
    actor: Actor = Depends(require_roles(*READ_ROLES)),
):
    """Resolved voice catalog: only controls a provider actually supports.

    This is read-only and performs no network access. A provider that is
    configured but not installed is reported as ``unavailable`` with a reason
    code instead of being hidden, so the operator knows what to provision.
    """
    snapshot = speech_providers.catalog()
    result = snapshot.model_dump()
    result["catalog_sha256"] = speech_providers.catalog_digest(snapshot)
    return result


@app.get("/v1/speech/config", operation_id="getSpeechConfiguration")
def get_speech_configuration(
    actor: Actor = Depends(require_roles("administrator")),
):
    """Redacted speech configuration for an administrator (presence, not values)."""
    return speech_providers.redacted_config(speech_providers.config_from_settings())


@app.get("/v1/projects/{project_id}/narrations/{narration_id}/provenance")
def get_narration_provenance(
    project_id: str, narration_id: str,
    actor: Actor = Depends(require_roles(*READ_ROLES)), db: Session = Depends(db_session),
):
    """Generation provenance of the most recent narration render."""
    row = _narration_row(db, actor, project_id, narration_id)
    artifact = db.execute(
        select(WorkflowArtifact).join(Job, WorkflowArtifact.job_id == Job.id).where(
            WorkflowArtifact.project_id == row.project_id,
            WorkflowArtifact.filename == "provenance.json",
            Job.spec["narration_id"].as_string() == row.id,
        ).order_by(WorkflowArtifact.created_at.desc())
    ).scalars().first()
    if artifact is None:
        raise HTTPException(404, "No narration provenance recorded yet")
    try:
        path = private_file(ARTIFACT_ROOT, artifact.relative_path)
        if path.stat().st_size != artifact.size_bytes or path.stat().st_size > 262144:
            raise ValueError("provenance_size_mismatch")
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(409, "Narration provenance is unavailable") from exc


@app.post("/v1/projects/{project_id}/narrations/{narration_id}/retry", status_code=202)
def retry_narration(
    project_id: str, narration_id: str,
    actor: Actor = Depends(require_roles("viewer")), db: Session = Depends(db_session),
):
    row = _narration_row(db, actor, project_id, narration_id, True)
    previous = db.get(Job, row.job_id)
    if row.stage != "failed" or previous.status != "failed" or previous.spec["attempt"] >= 2:
        raise HTTPException(409, "Only failed eligible narration operations can be retried twice")
    phase = previous.spec["phase"]
    if phase == "training_draft":
        analysis = dict(row.analysis or {})
        analysis.pop("training_generation_diagnostics", None)
        row.analysis = analysis
    job = _new_narration_job(db, actor, row, phase, previous.spec["attempt"] + 1)
    if phase == "voice_preview":
        job.spec = {**job.spec, "return_stage": previous.spec["return_stage"]}
    elif phase == "training_draft":
        job.spec = {**job.spec, "training": previous.spec["training"]}
    db.commit()
    dispatch_outbox(job.id)
    return _narration_result(db, row)


@app.post(
    "/v1/projects/{project_id}/agent/proposals",
    response_model=AgentProposalResult,
    status_code=201,
)
def create_agent_proposal(
    project_id: str,
    payload: AgentTask,
    actor: Actor = Depends(require_roles("viewer", "producer", "administrator")),
    db: Session = Depends(db_session),
):
    reject_agent_service(actor)
    if not get_settings().agents_enabled:
        raise HTTPException(503, "Agent adapter is disabled")
    _, project_role = require_project_role(db, actor, project_id, {"owner", "editor"})
    if project_role not in {"owner", "editor"}:
        raise HTTPException(403, "Project permission denied")
    try:
        with heavy_inference_lease("agent:propose"):
            raw_output = get_agent_adapter().propose(payload.task, ALLOWED_TOOLS)
    except InferenceCoordinationError as exc:
        raise HTTPException(503, str(exc)) from None
    except AgentUnavailableError:
        raise HTTPException(503, "Agent adapter is unavailable") from None
    except Exception:
        raise HTTPException(502, "Agent proposal failed") from None
    try:
        output = validate_agent_output(raw_output)
    except ValueError:
        raise HTTPException(422, "Malformed agent output") from None

    call = output.tool_calls[0]
    proposal = AgentProposal(
        id=str(uuid.uuid4()),
        project_id=project_id,
        proposer=actor.name,
        tool_name=call.name,
        arguments=call.arguments.model_dump(),
        status="pending",
    )
    db.add(proposal)
    db.flush()
    db.add(
        AgentAudit(
            project_id=project_id,
            proposal_id=proposal.id,
            actor=actor.name,
            action="proposed",
        )
    )
    db.commit()
    return AgentProposalResult(
        id=proposal.id,
        project_id=project_id,
        tool=proposal.tool_name,
        status=proposal.status,
    )


def resolve_agent_proposal(
    project_id: str,
    proposal_id: str,
    actor: Actor,
    db: Session,
    decision: str,
) -> AgentDecisionResult:
    if "agent_service" in actor.roles:
        raise HTTPException(403, "Human approval required")
    require_project_role(db, actor, project_id, {"owner", "reviewer"})
    proposal = db.get(AgentProposal, proposal_id)
    if not proposal or proposal.project_id != project_id:
        raise HTTPException(404, "Proposal not found")
    if proposal.status != "pending":
        raise HTTPException(409, "Proposal is no longer pending")
    if decision == "approved" and proposal.proposer == actor.name:
        raise HTTPException(403, "Proposers cannot approve their own proposals")

    job_result = None
    job_id = None
    if decision == "approved":
        try:
            output = validate_agent_output(
                {
                    "tool_calls": [
                        {"name": proposal.tool_name, "arguments": proposal.arguments}
                    ]
                }
            )
        except ValueError:
            raise HTTPException(409, "Proposal is no longer valid") from None
        job = Job(
            id=str(uuid.uuid4()),
            project_id=project_id,
            owner=proposal.proposer,
            operation=output.tool_calls[0].arguments.operation,
            status="dispatch_pending",
            spec={"operation": output.tool_calls[0].arguments.operation},
        )
        db.add(job)
        db.flush()
        db.add(DispatchOutbox(job_id=job.id, status="pending"))
        db.add(Audit(job_id=job.id, actor=actor.name, action="dispatch_pending"))
        job_id = job.id
    transition_result = db.execute(
        update(AgentProposal)
        .where(
            AgentProposal.id == proposal.id,
            AgentProposal.project_id == project_id,
            AgentProposal.status == "pending",
        )
        .values(
            status=decision,
            approver=actor.name,
            resolved_at=datetime.now(UTC),
            job_id=job_id,
        )
    )
    if transition_result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Proposal is no longer pending")
    db.add(
        AgentAudit(
            project_id=project_id,
            proposal_id=proposal.id,
            job_id=job_id,
            actor=actor.name,
            action=decision,
        )
    )
    db.commit()

    if job_id:
        if not dispatch_outbox(job_id):
            db.add(
                AgentAudit(
                    project_id=project_id,
                    proposal_id=proposal.id,
                    job_id=job_id,
                    actor="dispatcher",
                    action="dispatch_pending",
                )
            )
            db.commit()
        job = db.get(Job, job_id)
        db.refresh(job)
        job_result = _job_result(job)
    return AgentDecisionResult(id=proposal.id, status=decision, job=job_result)


@app.post(
    "/v1/projects/{project_id}/agent/proposals/{proposal_id}/approve",
    response_model=AgentDecisionResult,
)
def approve_agent_proposal(
    project_id: str,
    proposal_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "administrator")),
    db: Session = Depends(db_session),
):
    return resolve_agent_proposal(project_id, proposal_id, actor, db, "approved")


@app.post(
    "/v1/projects/{project_id}/agent/proposals/{proposal_id}/reject",
    response_model=AgentDecisionResult,
)
def reject_agent_proposal(
    project_id: str,
    proposal_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "administrator")),
    db: Session = Depends(db_session),
):
    return resolve_agent_proposal(project_id, proposal_id, actor, db, "rejected")


@app.post(
    "/v1/projects/{project_id}/agent/proposals/{proposal_id}/redispatch",
    response_model=AgentDecisionResult,
)
def redispatch_agent_job(
    project_id: str,
    proposal_id: str,
    actor: Actor = Depends(require_roles("viewer", "producer", "reviewer", "administrator")),
    db: Session = Depends(db_session),
):
    reject_agent_service(actor)
    require_project_role(db, actor, project_id, {"owner", "reviewer"})
    proposal = db.get(AgentProposal, proposal_id)
    if not proposal or proposal.project_id != project_id:
        raise HTTPException(404, "Proposal not found")
    if proposal.status != "approved" or not proposal.job_id:
        raise HTTPException(409, "Proposal has no approved job to redispatch")
    job = db.get(Job, proposal.job_id)
    if not job or job.project_id != project_id:
        raise HTTPException(409, "Approved job not found")
    if job.status != "dispatch_pending":
        raise HTTPException(409, "Job is not awaiting dispatch")

    outbox = db.get(DispatchOutbox, job.id)
    if outbox is None:
        raise HTTPException(409, "Dispatch intent is unavailable")
    outbox.status = "pending"
    outbox.available_at = datetime.now(UTC)
    outbox.lease_expires_at = None
    db.add(Audit(job_id=job.id, actor=actor.name, action="dispatch_retry_requested"))
    db.add(
        AgentAudit(
            project_id=project_id,
            proposal_id=proposal.id,
            job_id=job.id,
            actor=actor.name,
            action="redispatch_requested",
        )
    )
    db.commit()
    if dispatch_outbox(job.id):
        db.refresh(job)
        db.add(
            AgentAudit(
                project_id=project_id,
                proposal_id=proposal.id,
                job_id=job.id,
                actor=actor.name,
                action="redispatched",
            )
        )
        db.commit()
    else:
        db.add(
            AgentAudit(
                project_id=project_id,
                proposal_id=proposal.id,
                job_id=job.id,
                actor="dispatcher",
                action="dispatch_pending",
            )
        )
        db.commit()
    db.refresh(job)

    return AgentDecisionResult(
        id=proposal.id,
        status=proposal.status,
        job=JobResult(
            id=job.id,
            operation=job.operation,
            status=job.status,
            artifact=job.artifact,
            error=job.error,
        ),
    )
    return {"models": [{"id": "wan22-ti2v-5b", "operation": "wan22_t2v", "status": "requires_local_gpu_profile_and_approved_workflow"}]}
