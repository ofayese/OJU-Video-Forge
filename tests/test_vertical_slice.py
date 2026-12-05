"""End-to-end vertical slice: authenticate -> project -> media -> timeline ->
render -> retrieve -> reopen.

This test stitches together components that are otherwise tested only in
isolation (``test_auth_projects``, ``test_media_upload``, ``test_render_worker``)
into one authentic journey. It uses:

  * a real FastAPI ``TestClient`` over a throwaway SQLite database,
  * real FFmpeg to synthesise source media (a short clip *with* an audio
    stream, and a separate WAV),
  * the real render worker (``app.worker.execute``) driven exactly as the RQ
    consumer would drive it, and
  * real FFprobe to validate the produced artifact.

There is **no** Redis here: ``dispatch_outbox`` is stubbed to a no-op (the RQ
enqueue), and the worker is invoked directly. That matches the documented
contract (AGENTS.md S11: the outbox row is committed in the same transaction as
the job; the dispatcher delivers it later). What this proves is the API ->
persistence -> worker -> FFmpeg -> artifact -> retrieval path end to end;
what it does not prove is Redis delivery, which ``test_job_dispatch`` covers.

Skipped when FFmpeg/FFprobe are unavailable on the host.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import api, auth, worker
from app.api import app
from app.config import Settings
from app.core import Base, Job, get_db


def _h264_encoder() -> str:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=True,
    )
    for name in ("libx264", "libopenh264", "h264_nvenc", "h264_amf", "h264_mf"):
        if f" {name} " in result.stdout:
            return name
    raise RuntimeError("No H.264 encoder available")


def _make_clip_with_audio(path, encoder: str) -> None:
    """A 1s 160x90 clip carrying a real AAC audio stream (sine)."""
    subprocess.run(
        [
            shutil.which("ffmpeg"), "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=24:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", encoder, "-pix_fmt", "yuv420p", "-threads", "1",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", str(path),
        ],
        check=True,
    )


def _make_wav(path) -> None:
    subprocess.run(
        [
            shutil.which("ffmpeg"), "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=1",
            "-ar", "48000", "-ac", "2", str(path),
        ],
        check=True,
    )


def _ffprobe(path) -> dict:
    result = subprocess.run(
        [
            shutil.which("ffprobe"), "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    )
    return json.loads(result.stdout)


@pytest.fixture
def slice_client(tmp_path, monkeypatch) -> Iterator[tuple[TestClient, sessionmaker, object]]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(engine, expire_on_commit=False)

    def override_db():
        with test_session() as db:
            yield db

    # One artifact root shared by the API and the worker.
    artifact_root = tmp_path / "artifacts"
    artifact_root.mkdir()

    monkeypatch.setattr(auth, "get_settings", Settings)
    monkeypatch.setattr(api, "ARTIFACT_ROOT", artifact_root)
    monkeypatch.setattr(worker, "ARTIFACT_ROOT", artifact_root)
    monkeypatch.setattr(worker, "SessionLocal", test_session)
    # No Redis in a unit-style run: the job row + outbox are committed by the
    # API; we drive the worker directly instead of through RQ.
    monkeypatch.setattr(api, "dispatch_outbox", lambda _job_id: None)

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        yield client, test_session, artifact_root
    app.dependency_overrides.clear()
    engine.dispose()


def _register_and_login(client: TestClient) -> dict[str, str]:
    username = f"slice-{uuid.uuid4().hex[:8]}"
    password = "a-long-test-password"
    assert client.post(
        "/v1/auth/register", json={"username": username, "password": password}
    ).status_code == 201
    token = client.post(
        "/v1/auth/session", json={"username": username, "password": password}
    ).json()["access_token"]
    return {"Authorization": "Bearer " + token}


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="Local FFmpeg and FFprobe are not available",
)
def test_full_render_slice_authenticate_project_media_render_retrieve_reopen(
    slice_client,
) -> None:
    client, sessions, artifact_root = slice_client
    encoder = _h264_encoder()
    headers = _register_and_login(client)

    # 1. Create a project.
    project = client.post(
        "/v1/projects", headers=headers, json={"name": "Slice project"}
    )
    assert project.status_code == 201
    project_id = project.json()["id"]

    # 2. Import real media: a video (with audio) and a separate WAV.
    clip_path = artifact_root / "source_clip.mp4"
    wav_path = artifact_root / "source_audio.wav"
    _make_clip_with_audio(clip_path, encoder)
    _make_wav(wav_path)

    with clip_path.open("rb") as fh:
        vid = client.post(
            f"/v1/projects/{project_id}/media", headers=headers,
            files={"file": ("clip.mp4", fh, "video/mp4")},
        )
    assert vid.status_code == 201, vid.text
    video_id = vid.json()["id"]
    assert vid.json()["sha256"] == _sha256(clip_path)

    with wav_path.open("rb") as fh:
        aud = client.post(
            f"/v1/projects/{project_id}/media", headers=headers,
            files={"file": ("music.wav", fh, "audio/wav")},
        )
    assert aud.status_code == 201, aud.text
    audio_id = aud.json()["id"]

    # 3. Build a timeline and submit it.
    timeline = {
        "version": 1,
        "clips": [{"media_id": video_id, "in_ms": 0, "out_ms": 1000}],
        "output": {"profile": "preview", "format": "mp4"},
        "audio": {"media_id": audio_id, "in_ms": 0, "volume_percent": 50},
    }
    submitted = client.post(
        f"/v1/projects/{project_id}/jobs", headers={**headers, "Idempotency-Key": "slice-1"},
        json={"operation": "render_timeline_v1", "timeline": timeline},
    )
    assert submitted.status_code == 202, submitted.text
    job_id = submitted.json()["id"]
    assert submitted.json()["status"] == "dispatch_pending"

    # Idempotency: the same key returns the same job, not a second one.
    again = client.post(
        f"/v1/projects/{project_id}/jobs", headers={**headers, "Idempotency-Key": "slice-1"},
        json={"operation": "render_timeline_v1", "timeline": timeline},
    )
    assert again.status_code == 202
    assert again.json()["id"] == job_id

    # 4. Run the real worker (what the RQ consumer does).
    worker.execute(job_id)

    # 5. Monitor the job via the API.
    status = client.get(f"/v1/jobs/{job_id}", headers=headers)
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["status"] == "awaiting_review"
    assert body["error"] is None

    # 6. Retrieve the rendered artifact through the authenticated API.
    download = client.get(f"/v1/jobs/{job_id}/artifact", headers=headers)
    assert download.status_code == 200, download.text
    rendered = artifact_root / "downloaded_output.mp4"
    rendered.write_bytes(download.content)
    assert download.headers["X-Content-SHA256"] == _sha256(rendered)

    # 7. Validate the real output with FFprobe (container, streams, duration).
    probe = _ffprobe(rendered)
    assert "mp4" in probe["format"]["format_name"]
    kinds = {stream.get("codec_type") for stream in probe["streams"]}
    assert "video" in kinds, probe["streams"]
    assert "audio" in kinds, "timeline audio must be muxed into the output"
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert video["codec_name"] in {"h264", "hevc", "openh264"}
    assert (video["width"], video["height"]) == (640, 360)  # preview profile
    duration = float(probe["format"]["duration"])
    assert 0.9 <= duration <= 1.1, f"unexpected output duration {duration}"

    # 8. Reopen the project: state persists and the artifact still resolves.
    reopened = client.get(f"/v1/projects/{project_id}", headers=headers)
    assert reopened.status_code == 200
    assert reopened.json()["name"] == "Slice project"
    redownload = client.get(f"/v1/jobs/{job_id}/artifact", headers=headers)
    assert redownload.status_code == 200
    assert redownload.content == download.content

    # Provenance recorded alongside the render.
    with sessions() as db:
        job = db.scalar(select(Job).where(Job.id == job_id))
        assert job.status == "awaiting_review"
        assert job.artifact_sha256 == download.headers["X-Content-SHA256"]


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="Local FFmpeg and FFprobe are not available",
)
def test_slice_isolation_other_user_cannot_reach_job_or_artifact(slice_client) -> None:
    client, _sessions, artifact_root = slice_client
    encoder = _h264_encoder()
    owner = _register_and_login(client)
    stranger = _register_and_login(client)

    project_id = client.post(
        "/v1/projects", headers=owner, json={"name": "Private slice"}
    ).json()["id"]

    clip_path = artifact_root / "clip.mp4"
    _make_clip_with_audio(clip_path, encoder)
    with clip_path.open("rb") as fh:
        video_id = client.post(
            f"/v1/projects/{project_id}/media", headers=owner,
            files={"file": ("clip.mp4", fh, "video/mp4")},
        ).json()["id"]

    job_id = client.post(
        f"/v1/projects/{project_id}/jobs", headers={**owner, "Idempotency-Key": "iso-1"},
        json={"operation": "render_timeline_v1", "timeline": {
            "version": 1, "clips": [{"media_id": video_id, "in_ms": 0, "out_ms": 1000}],
            "output": {"profile": "preview", "format": "mp4"},
        }},
    ).json()["id"]
    worker.execute(job_id)

    # The stranger is a different project member? No - a non-member: 404, not 403.
    assert client.get(f"/v1/projects/{project_id}", headers=stranger).status_code == 404
    assert client.get(f"/v1/jobs/{job_id}", headers=stranger).status_code == 404
    assert client.get(f"/v1/jobs/{job_id}/artifact", headers=stranger).status_code == 404
    assert client.post(
        f"/v1/projects/{project_id}/jobs", headers={**stranger, "Idempotency-Key": "x"},
        json={"operation": "render_timeline_v1", "timeline": {
            "version": 1, "clips": [{"media_id": video_id, "in_ms": 0, "out_ms": 1000}],
            "output": {"profile": "preview", "format": "mp4"},
        }},
    ).status_code == 404


def _sha256(path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
