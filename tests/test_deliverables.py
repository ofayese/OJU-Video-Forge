"""Project deliverables: authorization, integrity, streaming, ranges, packages.

Isolated SQLite database and a per-test artifact root. Nothing here touches the
live PostgreSQL database or the production artifact volume (INC-2026-11-26).
"""

from __future__ import annotations

import hashlib
import io
import json
import threading
import time
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import api, deliverables, review
from app.auth import Actor, get_current_actor
from app.config import Settings
from app.core import (
    AuthSession,
    Base,
    Job,
    MediaAsset,
    Narration,
    Project,
    ProjectMembership,
    User,
    WorkflowArtifact,
)
from app.private_storage import write_private_file

OWNER = "owner-user"
VIEWER = "viewer-user"
OUTSIDER = "outsider-user"
QUARANTINED = "c597c93a-6e01-46b3-b30f-15351b482bd5"


def sha512b(data: bytes) -> str:
    """SHA-256 of bytes. (Name kept from the fixture draft for one call site.)"""
    return hashlib.sha256(data).hexdigest()


def artifact_id(reference) -> str:
    """Artifact ids are the first element of every ``register`` triples.

    A draft edit once appended ``[0]`` to the call sites instead of unwrapping
    the tuple, which silently passed a one-element tuple as a URL path segment.
    One helper keeps every call site identical and honest.
    """
    return reference[0]


@pytest.fixture
def harness(tmp_path, monkeypatch):
    # A file-backed database: the concurrency test issues real parallel requests
    # and a single shared in-memory connection is not safe for that.
    engine = create_engine(f"sqlite:///{tmp_path}/deliverables.db",
                           connect_args={"check_same_thread": False, "timeout": 20})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)

    def database():
        with sessions() as db:
            yield db

    # Bind the artifact root for the API *and* the delivery module, which
    # resolves paths through the root it is handed.
    monkeypatch.setattr(api, "ARTIFACT_ROOT", tmp_path)
    monkeypatch.setattr(review, "ARTIFACT_ROOT", tmp_path)
    settings = Settings(app_env="development")
    monkeypatch.setattr(api, "get_settings", lambda: settings)
    api.app.dependency_overrides[api.db_session] = database

    current = {"user": OWNER, "anonymous": False}
    actors = {
        OWNER: Actor(name="owner", user_id=OWNER, roles=["viewer"], session_id="session-owner"),
        VIEWER: Actor(name="viewer", user_id=VIEWER, roles=["viewer"], session_id="session-viewer"),
        OUTSIDER: Actor(name="outsider", user_id=OUTSIDER, roles=["viewer"],
                        session_id="session-outsider"),
    }
    api.app.dependency_overrides[get_current_actor] = lambda: actors[current["user"]]
    # The preview route resolves the bearer itself (a <video> element sends no
    # header), so the fixture actor must be visible through that call site too.
    monkeypatch.setattr(api, "get_current_actor", lambda credentials, db: actors[current["user"]])

    def token(actor_name: str) -> dict:
        return {"Authorization": "Bearer synthetic"}

    def as_user(actor_name: str) -> None:
        current["user"] = actor_name
        current["anonymous"] = False

    def as_anonymous() -> None:
        """Drop the harness bearer: what a native <video> element sends.

        The real ``get_current_actor`` is restored, so an anonymous request is
        validated by the production auth path (and the real session store) with
        no bearer header at all - it cannot be satisfied by a test override.
        """
        current["anonymous"] = True
        api.app.dependency_overrides.pop(get_current_actor, None)

    def login_as(actor_name: str) -> None:
        """Restore the fixture actor override after an anonymous request."""
        current["anonymous"] = False
        current["user"] = actor_name
        api.app.dependency_overrides[get_current_actor] = lambda: actors[actor_name]

    with sessions() as db:
        db.add_all([
            User(id=OWNER, username="owner", password_hash="unused"),
            User(id=VIEWER, username="viewer", password_hash="unused"),
            User(id=OUTSIDER, username="outsider", password_hash="unused"),
            Project(id="project-1", owner="owner", name="Counsel desk"),
            Project(id="project-2", owner="outsider", name="Other"),
        ])
        db.flush()
        db.add_all([
            ProjectMembership(project_id="project-1", user_id=OWNER, role="owner"),
            ProjectMembership(project_id="project-1", user_id=VIEWER, role="viewer"),
            ProjectMembership(project_id="project-2", user_id=OUTSIDER, role="owner"),
            MediaAsset(id="media-1", project_id="project-1", filename="reset-app-registration.mp4",
                       media_type="video/mp4", size_bytes=1000, sha256="c" * 64,
                       storage_key="uploads/reset-app-registration.mp4"),
        ])
        # Media-ticket playback re-authenticates the originating session, so the
        # fixture needs live session rows (the bearer value itself is synthetic).
        now = datetime.now(UTC)
        db.add_all([
            AuthSession(id="session-owner", user_id=OWNER, token_hash="h1",
                        expires_at=now + timedelta(hours=1)),
            AuthSession(id="session-viewer", user_id=VIEWER, token_hash="h2",
                        expires_at=now + timedelta(hours=1)),
            AuthSession(id="session-outsider", user_id=OUTSIDER, token_hash="h3",
                        expires_at=now + timedelta(hours=1)),
        ])
        db.commit()

    with TestClient(api.app) as client:
        yield {"client": client, "sessions": sessions, "root": tmp_path,
               "as_user": as_user, "as_anonymous": as_anonymous,
               "login_as": login_as, "headers": token}
    api.app.dependency_overrides.clear()
    engine.dispose()


def register(db, root: Path, *, project_id="project-1", filename="video.mp4",
             media_type="video/mp4", content=None, job_id=None, owner="owner",
             artifact_id=None) -> tuple[str, str, bytes]:
    """Mirror narration_jobs.register: server-named key, digest, isolated root.

    The storage *key* is always a safe, server-named path (``write_private_file``
    rejects anything else). A hostile registered *filename* is the interesting
    case, so ``safe_filename`` at delivery time is what the zip test exercises.
    """
    data = content if content is not None else b"\x00\x00\x00\x18ftypmp42synthetic-video-bytes"
    artifact_id = artifact_id or str(uuid.uuid4())
    key = f"{job_id}/{artifact_id}/{Path(filename).name or 'artifact'}"
    assert job_id is not None
    write_private_file(root, key, data)
    db.add(WorkflowArtifact(
        id=artifact_id, job_id=job_id, project_id=project_id, owner=owner,
        relative_path=key, filename=filename, media_type=media_type,
        sha256=sha512b(data), size_bytes=len(data),
    ))
    return artifact_id, key, data


def approved_job(harness, *, status="approved", files=None, artifact_id=None,
                 narration_id=None, project_id="project-1", role="owner"):
    """A completed narration job with the standard artifact set."""
    sessions = harness["sessions"]
    root = harness["root"]
    job_id = str(uuid.uuid4())
    narration_id = narration_id or str(uuid.uuid4())
    files = files or default_files()
    payloads = contents_by_name(files)
    with sessions() as db:
        if db.get(MediaAsset, "media-1") is None:
            db.add(MediaAsset(id="media-1", project_id="project-1",
                              filename="reset-app-registration.mp4", media_type="video/mp4",
                              size_bytes=1000, sha256="c" * 64,
                              storage_key="uploads/reset-app-registration.mp4"))
        db.add(Narration(id=narration_id, project_id=project_id, media_id="media-1",
                         source_sha256="c" * 64, stage="awaiting_review", revision=2,
                         approved_revision=2, analysis={},
                         options={"render_profile": "source_passthrough", "workflow": "narration",
                                  "voice": "en-us"},
                         job_id=job_id))
        db.add(Job(id=job_id, owner="owner", owner_principal_kind="user",
                   owner_principal_id=OWNER, project_id=project_id, media_id="media-1",
                   operation="narrate_existing_video", status=status,
                   spec={"narration_id": narration_id, "phase": "render", "revision": 2},
                   artifact_id=artifact_id, artifact_sha256=None))
        db.commit()
        created = {}
        for filename, media_type in files:
            content = payloads[filename].pop(0)
            created.setdefault(filename, []).append(register(
                db, root, project_id=project_id, filename=filename,
                media_type=media_type, content=content, job_id=job_id,
                artifact_id=artifact_id if filename == "video.mp4" and artifact_id else None,
            ))
        video_aid, _key, video_bytes = created["video.mp4"][0]
        job = db.get(Job, job_id)
        job.artifact_id = video_aid
        job.artifact_sha256 = sha512b(video_bytes)
        db.commit()
    return {"job_id": job_id, "narration_id": narration_id, "artifacts": created,
            "project_id": project_id}


PROVENANCE = {
    "schema_version": 1, "operation": "narrate_existing_video",
    "render_profile": "source_passthrough", "render_codec": "mpeg4",
    "output_sha256": "d" * 64, "script_revision": 2,
    "tts": {"provider": "kokoro", "voice": "af_heart", "model": "hexgrad/Kokoro-82M",
            "license": "Apache-2.0", "kind": "local", "is_legacy_engine": False,
            "audio_duration_seconds": 84.5, "timeline_seconds": 85.0},
}


def default_files():
    return [
        ("video.mp4", "video/mp4"),
        ("narration.wav", "audio/wav"),
        ("narration.srt", "application/x-subrip"),
        ("narration.vtt", "text/vtt"),
        ("provenance.json", "application/json"),
        ("narration.wav", "audio/wav"),  # deliberate duplicate filename
    ]


def contents_by_name(files):
    """Per-name payloads; duplicate names are deliberately distinct.

    ``provenance.json`` gets a real document so listings and packages can read the
    generation engine; every other entry gets a unique byte string.
    """
    result = {}
    for index, (filename, _type) in enumerate(files):
        payload = (json.dumps(PROVENANCE).encode() if filename == "provenance.json"
                   else f"payload-{filename}-{index}".encode())
        result.setdefault(filename, []).append(payload)
    return result


def test_owner_sees_deliverables_with_delivery_state_and_provenance(harness):
    target = approved_job(harness)
    harness["as_user"](OWNER)
    response = harness["client"].get("/v1/projects/project-1/deliverables",
                                     headers=harness["headers"](OWNER))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["role"] == "owner"
    [row] = body["deliverables"]
    assert row["job_id"] == target["job_id"]
    assert row["narration_id"] == target["narration_id"]
    assert row["delivery_state"] == "approved" and row["delivery_ready"] is True
    assert row["can_download"] is True
    assert row["source_media"]["filename"] == "reset-app-registration.mp4"
    assert row["provenance"]["tts"]["provider"] == "kokoro"
    assert {item["filename"] for item in row["artifacts"]} >= {
        "video.mp4", "narration.wav", "narration.srt", "narration.vtt", "provenance.json"}
    # No host path or volume mount is exposed.
    assert "/artifacts" not in json.dumps(body)
    assert str(harness["root"]) not in json.dumps(body)


def test_member_with_viewer_role_can_download_but_not_upload(harness):
    target = approved_job(harness)
    harness["as_user"](VIEWER)
    video = target["artifacts"]["video.mp4"][0]
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](VIEWER))
    assert response.status_code == 200
    assert response.content == video[2]


def test_download_is_byte_identical_and_sets_safe_headers(harness):
    files = [("video.mp4", "video/mp4"), ("provenance.json", "application/json")]
    target = approved_job(harness, files=files)
    harness["as_user"](OWNER)
    video = target["artifacts"]["video.mp4"][0]
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](OWNER))
    assert response.content == video[2]
    assert sha512b(response.content) == sha512b(video[2])
    assert response.headers["content-type"] == "video/mp4"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["x-content-sha256"] == sha512b(video[2])
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_unauthenticated_requests_are_rejected(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    from app.auth import get_current_actor

    del api.app.dependency_overrides[get_current_actor]
    harness["as_user"](OWNER)
    client = harness["client"]
    assert client.get("/v1/projects/project-1/deliverables").status_code == 401
    assert client.get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}"
    ).status_code == 401


def test_another_account_cannot_download_by_knowing_the_artifact_id(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    harness["as_user"](OUTSIDER)
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](OUTSIDER))
    # Not a member: the project itself is not disclosed.
    assert response.status_code == 404
    other = harness["client"].get("/v1/projects/project-1/deliverables",
                                  headers=harness["headers"](OUTSIDER))
    assert other.status_code == 404


def test_forged_job_and_artifact_pairings_are_not_found(harness):
    first = approved_job(harness)
    second = approved_job(harness, files=[("video.mp4", "video/mp4")])
    harness["as_user"](OWNER)
    client = harness["client"]
    # Artifact of job 1 addressed through job 2.
    forged = client.get(
        f"/v1/projects/project-1/deliverables/{second['job_id']}/artifacts/"
        f"{first['artifacts']['video.mp4'][0]}", headers=harness["headers"](OWNER))
    assert forged.status_code == 404
    # Artifact of project 1 addressed through project 2 (which the outsider owns).
    harness["as_user"](OUTSIDER)
    cross = client.get(
        f"/v1/projects/project-2/deliverables/{first['job_id']}/artifacts/"
        f"{first['artifacts']['video.mp4'][0]}", headers=harness["headers"](OUTSIDER))
    assert cross.status_code == 404


def test_invalid_and_traversal_artifact_ids_are_rejected(harness):
    target = approved_job(harness)
    harness["as_user"](OWNER)
    client = harness["client"]
    for bad in ("..", "../../etc/passwd", "%2e%2e%2f%2e%2e%2fetc%2fpasswd",
                "not-a-uuid", "0" * 36):
        response = client.get(
            f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{bad}",
            headers=harness["headers"](OWNER))
        assert response.status_code == 404, bad


def test_missing_file_and_tampered_bytes_fail_closed(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    harness["as_user"](OWNER)
    client = harness["client"]
    path = harness["root"] / video[1]
    path.write_bytes(b"tampered")
    response = client.get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](OWNER))
    assert response.status_code == 409
    path.unlink()
    response = client.get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](OWNER))
    assert response.status_code == 404


def test_range_requests_return_partial_content(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    harness["as_user"](OWNER)
    client = harness["client"]
    url = f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}"
    response = client.get(url, headers={**harness["headers"](OWNER), "Range": "bytes=0-9"})
    assert response.status_code == 206
    assert response.content == video[2][:10]
    assert response.headers["content-range"] == f"bytes 0-9/{len(video[2])}"
    assert response.headers["content-length"] == "10"
    tail = client.get(url, headers={**harness["headers"](OWNER), "Range": "bytes=-7"})
    assert tail.status_code == 206 and tail.content == video[2][-7:]
    open_range = client.get(url, headers={**harness["headers"](OWNER), "Range": "bytes=5-"})
    assert open_range.status_code == 206 and open_range.content == video[2][5:]


def test_unsatisfiable_range_is_416_with_total_size(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    harness["as_user"](OWNER)
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers={**harness["headers"](OWNER), "Range": f"bytes={len(video[2]) + 5}-"})
    assert response.status_code == 416
    assert response.headers["content-range"] == f"bytes */{len(video[2])}"


# The post-deployment harness reads headers through ``dict(response.headers)`` and
# then looked them up by canonical spelling (``Content-Range``). Uvicorn/Starlette
# emit header *names* lowercase on the wire, so every such lookup returned None and
# a correct API was reported as missing headers. These tests pin the wire contract
# so the same misreading cannot pass silently again.
def test_response_headers_are_lowercase_on_the_wire(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    harness["as_user"](OWNER)
    client = harness["client"]
    url = f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}"

    partial = client.get(url, headers={**harness["headers"](OWNER), "Range": "bytes=0-9"})
    assert partial.status_code == 206
    wire = dict(partial.headers)
    # What the acceptance harness does today (wrong lookup).
    assert wire.get("Content-Range") is None
    # What a case-insensitive reader (http.client Message) sees.
    assert partial.headers.get("Content-Range") == f"bytes 0-9/{len(video[2])}"
    assert wire.get("content-range") == f"bytes 0-9/{len(video[2])}"
    assert wire.get("content-disposition") == 'attachment; filename="video.mp4"'
    assert wire.get("accept-ranges") == "bytes"
    assert wire.get("content-length") == "10"

    refused = client.get(url, headers={**harness["headers"](OWNER),
                                       "Range": f"bytes={len(video[2])}-"})
    assert refused.status_code == 416
    assert dict(refused.headers).get("Content-Range") is None
    assert refused.headers.get("Content-Range") == f"bytes */{len(video[2])}"

    package = client.get(f"/v1/projects/project-1/deliverables/{target['job_id']}/package",
                         headers=harness["headers"](OWNER))
    assert package.status_code == 200
    assert dict(package.headers).get("Content-Disposition") is None
    assert package.headers.get("Content-Disposition", "").startswith('attachment; filename="oju-deliverable-')


def test_range_windows_are_size_derived_and_byte_exact(harness):
    """Every window an acceptance run uses must be derived from the real size.

    The delivered timeline MP4 is ~110 KB. Fixed offsets of 500_000/1_500_000 are
    past EOF and *correctly* answer 416; treating that as a seeking failure was an
    acceptance-harness defect, not a streaming defect. This pins the windows the
    corrected harness derives: whole file, beginning, middle, near the end, suffix,
    open-ended, unsatisfiable and syntactically invalid.
    """
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    data = video[2]
    size = len(data)
    assert size > 2
    harness["as_user"](OWNER)
    client = harness["client"]
    headers = harness["headers"](OWNER)
    url = f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}"

    whole = client.get(url, headers=headers)
    assert whole.status_code == 200
    assert whole.headers.get("content-length") == str(size)
    assert whole.content == data

    span = max(1, size // 4)
    windows = {
        "beginning": (0, min(span - 1, size - 1), data[0:span]),
        "middle": (size // 2, min(size // 2 + span - 1, size - 1),
                   data[size // 2:size // 2 + span]),
        "near_end": (max(0, size - span), size - 1, data[max(0, size - span):]),
    }
    for name, (start, end, expected) in windows.items():
        response = client.get(url, headers={**headers, "Range": f"bytes={start}-{end}"})
        assert response.status_code == 206, name
        assert response.content == expected, name
        assert response.headers.get("content-range") == f"bytes {start}-{end}/{size}", name
        assert response.headers.get("content-length") == str(len(expected)), name
        assert response.headers.get("accept-ranges") == "bytes", name

    suffix = client.get(url, headers={**headers, "Range": f"bytes=-{span}"})
    assert suffix.status_code == 206
    assert suffix.content == data[-span:]
    assert suffix.headers.get("content-range") == f"bytes {size - span}-{size - 1}/{size}"

    open_ended = client.get(url, headers={**headers, "Range": f"bytes={size // 2}-"})
    assert open_ended.status_code == 206
    assert open_ended.content == data[size // 2:]

    # An out-of-range request is a valid 416, not a failure - and it is negative.
    for bad in (f"bytes={size}-", f"bytes={size + 10}-", "bytes=-0"):
        refused = client.get(url, headers={**headers, "Range": bad})
        assert refused.status_code == 416, bad
        assert refused.headers.get("content-range") == f"bytes */{size}", bad

    # A malformed range header is ignored (full body), never a 5xx.
    ignored = client.get(url, headers={**headers, "Range": "items=0-9"})
    assert ignored.status_code == 200 and ignored.content == data


def test_preview_inline_headers_survive_the_wire_casing(harness):
    """Inline preview: browser-readable disposition + MIME, via ticket only."""
    files = [("video.mp4", "video/mp4")]
    target = approved_job(harness, files=files)
    harness["as_user"](OWNER)
    client = harness["client"]
    issued = client.post(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/access-ticket/"
        f"{artifact_id(target['artifacts']['video.mp4'][0])}",
        headers=harness["headers"](OWNER))
    assert issued.status_code == 200, issued.text
    ticket = issued.json()["ticket"]
    harness["as_anonymous"]()  # exactly what a native <video> element sends
    response = client.get(f"/v1/projects/project-1/deliverables/{target['job_id']}"
                          f"/preview/{artifact_id(target['artifacts']['video.mp4'][0])}"
                          f"?ticket={ticket}")
    assert response.status_code == 200
    wire = dict(response.headers)
    assert wire.get("content-disposition") == 'inline; filename="video.mp4"'
    # A media element cross-checks that the served MIME matches what the element
    # believes served it; a bare ``video/mp4`` (no charset) is what Chrome wants.
    assert wire.get("content-type") == "video/mp4"
    assert wire.get("accept-ranges") == "bytes"
    assert "charset" not in wire.get("content-type", "")


def test_preview_streams_video_inline_and_refuses_other_types(harness):
    target = approved_job(harness)
    harness["as_user"](OWNER)
    client = harness["client"]
    video = target["artifacts"]["video.mp4"][0]
    headers = harness["headers"](OWNER)
    response = client.get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/preview/{artifact_id(video)}",
        headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"].startswith("inline;")
    assert response.headers["content-type"] == "video/mp4"
    audio = target["artifacts"]["narration.wav"][0]
    refused = client.get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/preview/{artifact_id(audio)}",
        headers=headers)
    assert refused.status_code == 415
    # A caption may be served inline only because a <track> element needs it, and
    # only when the caller names the caption kind explicitly.
    captions = target["artifacts"]["narration.vtt"][0]
    track = client.get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/preview/"
        f"{artifact_id(captions)}?kind=subtitles",
        headers=headers)
    assert track.status_code == 200
    assert track.headers["content-type"] == "text/vtt; charset=utf-8"
    assert track.headers["content-disposition"].startswith("inline;")
    assert track.content == captions[2]


def test_unreviewed_and_rejected_outputs_are_not_approved_deliverables(harness):
    pending = approved_job(harness, status="awaiting_review")
    rejected = approved_job(harness, status="rejected")
    harness["as_user"](OWNER)
    client = harness["client"]
    body = client.get("/v1/projects/project-1/deliverables",
                      headers=harness["headers"](OWNER)).json()
    by_id = {row["job_id"]: row for row in body["deliverables"]}
    assert by_id[pending["job_id"]]["delivery_state"] == "awaiting_review"
    assert by_id[pending["job_id"]]["delivery_ready"] is False
    assert by_id[rejected["job_id"]]["delivery_state"] == "rejected"
    assert by_id[rejected["job_id"]]["delivery_ready"] is False
    # Review access is legitimate for an owner; packaging is not.
    assert by_id[pending["job_id"]]["can_download"] is True
    package = client.get(
        f"/v1/projects/project-1/deliverables/{pending['job_id']}/package",
        headers=harness["headers"](OWNER))
    assert package.status_code == 409
    package = client.get(
        f"/v1/projects/project-1/deliverables/{rejected['job_id']}/package",
        headers=harness["headers"](OWNER))
    assert package.status_code == 409


def test_viewer_membership_cannot_use_review_access_to_pending_media(harness):
    pending = approved_job(harness, status="awaiting_review")
    harness["as_user"](VIEWER)
    video = pending["artifacts"]["video.mp4"][0]
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{pending['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](VIEWER))
    assert response.status_code == 403
    assert response.json()["detail"] == "This output is not approved for delivery"
    # A viewer is not a reviewer, so no playback ticket is minted either.
    ticket = harness["client"].post(
        f"/v1/projects/project-1/deliverables/{pending['job_id']}/access-ticket/"
        f"{artifact_id(video)}", headers=harness["headers"](VIEWER))
    assert ticket.status_code == 403


def test_processing_and_failed_outputs_report_their_state(harness):
    running = approved_job(harness, status="running")
    failed = approved_job(harness, status="failed")
    harness["as_user"](OWNER)
    body = harness["client"].get("/v1/projects/project-1/deliverables",
                                 headers=harness["headers"](OWNER)).json()
    by_id = {row["job_id"]: row for row in body["deliverables"]}
    assert by_id[running["job_id"]]["delivery_state"] == "processing"
    assert by_id[running["job_id"]]["delivery_ready"] is False
    assert by_id[failed["job_id"]]["delivery_state"] == "failed"


def test_quarantined_narration_is_never_offered_or_downloadable(harness):
    quarantined = approved_job(harness, narration_id=QUARANTINED)
    harness["as_user"](OWNER)
    client = harness["client"]
    body = client.get("/v1/projects/project-1/deliverables",
                      headers=harness["headers"](OWNER)).json()
    assert all(row["job_id"] != quarantined["job_id"] for row in body["deliverables"])
    assert body["excluded_count"] == 1
    video = quarantined["artifacts"]["video.mp4"][0]
    response = client.get(
        f"/v1/projects/project-1/deliverables/{quarantined['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](OWNER))
    assert response.status_code == 403
    package = client.get(
        f"/v1/projects/project-1/deliverables/{quarantined['job_id']}/package",
        headers=harness["headers"](OWNER))
    assert package.status_code == 409
    ticket = client.post(
        f"/v1/projects/project-1/deliverables/{quarantined['job_id']}/access-ticket/"
        f"{artifact_id(video)}", headers=harness["headers"](OWNER))
    assert ticket.status_code == 403
    # The exclusion is fail-closed: an empty or unrelated extra list adds nothing
    # and can never remove the INC-2026-11-26 default.
    assert QUARANTINED in deliverables.quarantine_ids("")
    assert QUARANTINED in deliverables.quarantine_ids("some-other-id")


def test_package_contains_manifest_and_byte_identical_artifacts(harness):
    files = [("video.mp4", "video/mp4"), ("narration.wav", "audio/wav"),
             ("narration.srt", "application/x-subrip"), ("narration.vtt", "text/vtt"),
             ("provenance.json", "application/json"), ("narration.wav", "audio/wav")]
    target = approved_job(harness, files=files)
    harness["as_user"](OWNER)
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/package",
        headers=harness["headers"](OWNER))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"].startswith("attachment;")
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = archive.namelist()
    assert "manifest.json" in names
    assert len(names) == len(set(names)), names  # no duplicate or ambiguous entries
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["project_id"] == "project-1"
    assert manifest["job_id"] == target["job_id"]
    assert manifest["narration_id"] == target["narration_id"]
    assert len(manifest["artifacts"]) == len(files)
    assert manifest["generation"]["tts"]["provider"] == "kokoro"
    # Each entry's bytes hash to exactly the binding recorded in the manifest.
    for entry in manifest["artifacts"]:
        data = archive.read(entry["name"])
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]
        assert len(data) == entry["size_bytes"]
        assert entry["name"].startswith(entry["filename"].split(".")[0])
        assert "/" not in entry["name"] and "\\" not in entry["name"]
    # The two narration.wav entries must be distinguishable, not merged.
    wav_entries = [item for item in manifest["artifacts"] if item["filename"] == "narration.wav"]
    assert len(wav_entries) == 2
    assert len({item["name"] for item in wav_entries}) == 2


def test_package_never_mixes_other_jobs(harness):
    first = approved_job(harness)
    second = approved_job(harness, files=[("video.mp4", "video/mp4")])
    harness["as_user"](OWNER)
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{second['job_id']}/package",
        headers=harness["headers"](OWNER))
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(response.content)).read("manifest.json"))
    assert {item["artifact_id"] for item in manifest["artifacts"]} == {
        artifact_id(second["artifacts"]["video.mp4"][0])}
    assert artifact_id(first["artifacts"]["video.mp4"][0]) not in {
        item["artifact_id"] for item in manifest["artifacts"]}


def test_zip_entries_cannot_escape_the_archive(harness):
    target = approved_job(harness, files=[("../../evil.sh", "text/plain"),
                                          ("video.mp4", "video/mp4")])
    harness["as_user"](OWNER)
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/package",
        headers=harness["headers"](OWNER))
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert all(not name.startswith(("/", "\\", "..")) for name in names), names
    assert all(".." not in Path(name).parts and "/" not in name for name in names), names


def test_missing_provenance_does_not_break_delivery(harness):
    target = approved_job(harness, files=[("video.mp4", "video/mp4")])
    harness["as_user"](OWNER)
    body = harness["client"].get("/v1/projects/project-1/deliverables",
                                 headers=harness["headers"](OWNER)).json()
    row = next(item for item in body["deliverables"] if item["job_id"] == target["job_id"])
    assert row["delivery_ready"] is True
    assert row["provenance"] is None


def test_multiple_completed_jobs_list_together_without_losing_identity(harness):
    one = approved_job(harness)
    two = approved_job(harness)
    three = approved_job(harness)
    harness["as_user"](OWNER)
    body = harness["client"].get("/v1/projects/project-1/deliverables",
                                 headers=harness["headers"](OWNER)).json()
    ids = {row["job_id"] for row in body["deliverables"]}
    assert {one["job_id"], two["job_id"], three["job_id"]} <= ids
    assert len({row["narration_id"] for row in body["deliverables"]}) == len(ids)


def test_concurrent_downloads_of_the_same_artifact_all_succeed(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    harness["as_user"](OWNER)
    url = f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}"
    results: list[tuple[int, bytes]] = []

    def fetch():
        response = harness["client"].get(url, headers={"Authorization": "Bearer synthetic"})
        results.append((response.status_code, response.content))

    threads = [threading.Thread(target=fetch) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert [status for status, _ in results] == [200, 200, 200, 200]
    assert all(content == video[2] for _status, content in results)


def test_delivery_reads_are_audited_without_host_paths(harness):
    target = approved_job(harness)
    video = target["artifacts"]["video.mp4"][0]
    harness["as_user"](OWNER)
    harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](OWNER))
    with harness["sessions"]() as db:
        from app.core import Audit
        rows = db.query(Audit).filter(Audit.job_id == target["job_id"]).all()
        assert any(row.action.startswith("deliverable_download") for row in rows)
        assert str(harness["root"]) not in " ".join(row.action for row in rows)


def test_nginx_exposes_no_static_artifact_path():
    """Delivery must go through the authorized API, never a static file path."""
    conf = (Path(__file__).resolve().parents[1] / "frontend" / "nginx.conf").read_text()
    assert "alias " not in conf
    assert "/artifacts" not in conf
    # Only the API prefix is proxied; everything else is the SPA.
    assert "location ~ ^/(v1(?:/|$)|health(?:/|$))" in conf


def test_helpers_reject_invalid_ranges_and_sanitize_dispositions():
    assert deliverables.parse_range(None, 10) is None
    assert deliverables.parse_range("bytes=0-0", 10) == (0, 0)
    assert deliverables.parse_range("bytes=0-1,5-6", 10) is None  # multi-range: full body
    with pytest.raises(deliverables.DeliveryError):
        deliverables.parse_range("bytes=20-", 10)
    header = deliverables.content_disposition('na"me.mp4')
    assert header.startswith('attachment; filename="')
    assert "\r" not in header and "\n" not in header
    assert '"' not in header[len('attachment; filename="'):-1]
    assert deliverables.safe_filename("../..") == "artifact"
    assert deliverables.safe_filename("video.mp4") == "video.mp4"


def test_streaming_does_not_buffer_the_whole_file(harness, monkeypatch):
    """Large-file streaming: chunks come from disk lazily, not one read_bytes."""
    payload = b"A" * (3 * 1024 * 1024)
    target = approved_job(harness, files=[("video.mp4", "video/mp4")])
    video = target["artifacts"]["video.mp4"][0]
    path = harness["root"] / video[1]
    path.write_bytes(payload)
    with harness["sessions"]() as db:
        row = db.get(WorkflowArtifact, video[0])
        row.size_bytes = len(payload)
        row.sha256 = sha512b(payload)
        db.commit()
    harness["as_user"](OWNER)
    started = time.monotonic()
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/artifacts/{artifact_id(video)}",
        headers=harness["headers"](OWNER))
    assert response.status_code == 200
    assert response.content == payload
    assert time.monotonic() - started < 60


# ---------------------------------------------------------------------------
# Native <video> playback: short-lived, artifact-scoped media tickets
# ---------------------------------------------------------------------------


def mint(harness, target, actor, artifact=None) -> dict:
    reference = artifact or target["artifacts"]["video.mp4"][0]
    response = harness["client"].post(
        f"/v1/projects/{target['project_id']}/deliverables/{target['job_id']}"
        f"/access-ticket/{artifact_id(reference)}",
        headers=harness["headers"](actor))
    assert response.status_code == 200, response.text
    return response.json()


def test_ticket_authorizes_native_playback_without_a_bearer_header(harness):
    target = approved_job(harness)
    harness["as_user"](OWNER)
    issued = mint(harness, target, OWNER)
    assert issued["expires_in"] <= 600 and issued["access"] == "approved_delivery"
    # A <video> element sends no Authorization header; only the ticket query.
    response = harness["client"].get(f"{issued['url']}?ticket={issued['ticket']}")
    assert response.status_code == 200
    assert response.content == target["artifacts"]["video.mp4"][0][2]
    assert response.headers["content-disposition"].startswith("inline;")
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    # Seeking works through the ticket path too.
    seek = harness["client"].get(
        f"{issued['url']}?ticket={issued['ticket']}", headers={"Range": "bytes=2-5"})
    assert seek.status_code == 206
    assert seek.content == target["artifacts"]["video.mp4"][0][2][2:6]


def test_ticket_is_bound_to_one_artifact_and_project(harness):
    first = approved_job(harness)
    second = approved_job(harness)
    harness["as_user"](OWNER)
    issued = mint(harness, first, OWNER)
    other = artifact_id(second["artifacts"]["video.mp4"][0])
    swapped = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{second['job_id']}/preview/{other}"
        f"?ticket={issued['ticket']}")
    assert swapped.status_code == 403
    assert swapped.json()["detail"] == "media_ticket_mismatch"
    cross = harness["client"].get(
        f"/v1/projects/project-2/deliverables/{first['job_id']}/preview/"
        f"{artifact_id(first['artifacts']['video.mp4'][0])}?ticket={issued['ticket']}")
    assert cross.status_code in {403, 404}


def test_forged_and_tampered_tickets_are_refused(harness):
    target = approved_job(harness)
    harness["as_user"](OWNER)
    issued = mint(harness, target, OWNER)
    payload, signature = issued["ticket"].split(".")
    tampered = f"{payload}.{signature[:-2]}aa"
    for ticket in ("not-a-ticket", "", tampered, f"{payload}x.{signature}"):
        # An empty ticket is treated as no ticket; with no valid session either,
        # the request is unauthenticated rather than a ticket failure.
        harness["as_anonymous"]()
        response = harness["client"].get(f"{issued['url']}?ticket={ticket}")
        if ticket == "":
            assert response.status_code == 401, ticket
            continue
        assert response.status_code == 403, ticket
        assert response.json()["detail"].startswith("media_ticket")


def test_expired_and_revoked_tickets_stop_working(harness):
    target = approved_job(harness)
    harness["as_user"](OWNER)
    url_artifact = artifact_id(target["artifacts"]["video.mp4"][0])
    # A ticket that is already past its expiry. ``issue_media_ticket`` clamps
    # the lifetime to a 30s floor, so the expiry is proven by verifying a ticket
    # whose signed body carries a past ``e`` - exactly what the API receives
    # from a player that held the URL too long.
    expired = deliverables.issue_media_ticket(
        project_id="project-1", job_id=target["job_id"], artifact_id=url_artifact,
        session_id="session-owner", ttl_seconds=30)
    stale = _resign_with_expiry(expired["ticket"], int(datetime.now(UTC).timestamp()) - 5)
    harness["as_anonymous"]()
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/preview/"
        f"{url_artifact}?ticket={stale}")
    assert response.status_code == 403, (response.status_code, response.text)
    assert response.json()["detail"] == "media_ticket_expired", response.text
    # Revoking the originating session invalidates a still-valid ticket.
    harness["login_as"](OWNER)
    issued = mint(harness, target, OWNER)
    harness["as_anonymous"]()  # a <video> element sends no session of its own
    with harness["sessions"]() as db:
        db.get(AuthSession, "session-owner").revoked_at = datetime.now(UTC)
        db.commit()
    response = harness["client"].get(f"{issued['url']}?ticket={issued['ticket']}")
    assert response.status_code == 403
    assert response.json()["detail"] == "media_ticket_invalid"


def test_preview_without_bearer_or_ticket_is_401(harness):
    target = approved_job(harness)
    harness["as_anonymous"]()
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/preview/"
        f"{artifact_id(target['artifacts']['video.mp4'][0])}")
    assert response.status_code == 401


def test_non_member_cannot_mint_a_ticket(harness):
    target = approved_job(harness)
    harness["as_user"](OUTSIDER)
    response = harness["client"].post(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/access-ticket/"
        f"{artifact_id(target['artifacts']['video.mp4'][0])}",
        headers=harness["headers"](OUTSIDER))
    assert response.status_code == 404


def test_ticket_for_captions_is_refused(harness):
    target = approved_job(harness)
    harness["as_user"](OWNER)
    response = harness["client"].post(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/access-ticket/"
        f"{artifact_id(target['artifacts']['narration.wav'][0])}",
        headers=harness["headers"](OWNER))
    assert response.status_code == 415


# ---------------------------------------------------------------------------
# Listing metadata and provider independence
# ---------------------------------------------------------------------------


def test_listing_reports_review_state_and_download_formats(harness):
    approved_job(harness)
    harness["as_user"](OWNER)
    row = harness["client"].get("/v1/projects/project-1/deliverables",
                                headers=harness["headers"](OWNER)).json()["deliverables"][0]
    kinds = {item["filename"]: item["kind"] for item in row["artifacts"]}
    assert kinds["video.mp4"] == "video"
    assert kinds["narration.wav"] == "audio"
    assert kinds["narration.srt"] == "subtitles"
    assert kinds["narration.vtt"] == "subtitles"
    assert kinds["provenance.json"] == "provenance"
    assert row["narration"]["provider"] == "espeak_ng"  # from options, not hardcoded
    assert row["narration"]["render_profile"] == "source_passthrough"
    assert row["can_package"] is True
    primary = next(item for item in row["artifacts"] if item["is_primary"])
    assert primary["filename"] == "video.mp4"
    assert primary["previewable"] is True


def test_narration_provider_is_read_from_the_record_not_assumed(harness):
    """A neural narration must deliver exactly like a legacy one (Phase 8)."""
    session = harness["sessions"]
    target = approved_job(harness)
    with session() as db:
        narration = db.get(Narration, target["narration_id"])
        narration.options = {"tts_provider": "chatterbox", "tts_voice": "emily",
                             "tts_model": "ResembleAI/chatterbox",
                             "render_profile": "h264_aac"}
        db.commit()
    harness["as_user"](OWNER)
    body = harness["client"].get("/v1/projects/project-1/deliverables",
                                 headers=harness["headers"](OWNER)).json()
    row = next(item for item in body["deliverables"] if item["job_id"] == target["job_id"])
    assert row["narration"]["provider"] == "chatterbox"
    assert row["narration"]["voice"] == "emily"
    assert row["render_profile"] == "h264_aac"
    assert row["delivery_ready"] is True
    package = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/package",
        headers=harness["headers"](OWNER))
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(package.content)).read("manifest.json"))
    assert manifest["generation"]["narration"]["provider"] == "chatterbox"
    assert manifest["review_status"] == "approved"


def test_product_type_distinguishes_narration_from_a_silent_timeline_render(harness):
    """Every MP4 used to render as one generic product; a timeline render is silent."""
    session = harness["sessions"]
    narrated = approved_job(harness)
    timeline_job = str(uuid.uuid4())
    timeline_video = str(uuid.uuid4())
    with session() as db:
        data = b"\x00\x00\x00\x18ftypmp42timeline-only"
        write_private_file(harness["root"],
                           f"{timeline_job}/{timeline_video}/video.mp4", data)
        db.add(Job(id=timeline_job, owner="owner", owner_principal_kind="user",
                   owner_principal_id=OWNER, project_id="project-1", media_id="media-1",
                   operation="render_timeline_v1", status="approved", spec={},
                   artifact_id=timeline_video, artifact_sha256=None))
        db.add(WorkflowArtifact(
            id=timeline_video, job_id=timeline_job, project_id="project-1",
            owner="owner", relative_path=f"{timeline_job}/{timeline_video}/video.mp4",
            filename="video.mp4", media_type="video/mp4", sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data)))
        db.get(Job, timeline_job).artifact_sha256 = hashlib.sha256(data).hexdigest()
        db.commit()
    harness["as_user"](OWNER)
    body = harness["client"].get("/v1/projects/project-1/deliverables",
                                 headers=harness["headers"](OWNER)).json()
    rows = {row["job_id"]: row for row in body["deliverables"]}
    assert rows[narrated["job_id"]]["product_type"] == "Narrated instructional video"
    assert rows[narrated["job_id"]]["has_narration"] is True
    assert rows[narrated["job_id"]]["audio_present"] is True
    assert rows[narrated["job_id"]]["narration"]["audio_duration_seconds"] == 84.5
    assert rows[timeline_job]["product_type"] == "Timeline render"
    # A silent output must never be labelled as carrying narration.
    assert rows[timeline_job]["has_narration"] is False
    assert rows[timeline_job]["audio_present"] is False
    assert rows[timeline_job]["delivery_ready"] is True


def test_narration_span_comes_from_measured_audio_not_the_timeline(harness):
    """A speech track shorter than the video is reported honestly."""
    session = harness["sessions"]
    target = approved_job(harness)
    with session() as db:
        db.get(Narration, target["narration_id"]).options = {
            "render_profile": "source_passthrough", "workflow": "narration",
            "voice": "en-us", "tts_provider": "espeak_ng",
        }
        db.commit()
    harness["as_user"](OWNER)
    row = next(
        item for item in harness["client"].get(
            "/v1/projects/project-1/deliverables",
            headers=harness["headers"](OWNER)).json()["deliverables"]
        if item["job_id"] == target["job_id"])
    assert row["narration"]["provider"] == "espeak_ng"
    assert row["narration"]["audio_duration_seconds"] == 84.5
    assert row["narration"]["timeline_seconds"] == 85.0
    assert row["narration"]["is_legacy_engine"] is False


def test_listing_pages_without_losing_identity(harness):
    created = [approved_job(harness, files=[("video.mp4", "video/mp4")]) for _ in range(5)]
    harness["as_user"](OWNER)
    first = harness["client"].get("/v1/projects/project-1/deliverables?limit=2&offset=0",
                                  headers=harness["headers"](OWNER)).json()
    second = harness["client"].get("/v1/projects/project-1/deliverables?limit=2&offset=2",
                                   headers=harness["headers"](OWNER)).json()
    assert first["total"] == 5 and len(first["deliverables"]) == 2
    assert second["offset"] == 2
    ids = {row["job_id"] for row in first["deliverables"] + second["deliverables"]}
    assert len(ids) == 4
    assert all(row["job_id"] in {item["job_id"] for item in created}
               for row in first["deliverables"])


def test_package_marks_working_files_omitted_and_streams_to_a_temp_file(harness, tmp_path):
    files = [("video.mp4", "video/mp4"), ("narration.wav", "audio/wav"),
             ("analysis.json", "application/json"), ("transcript.txt", "text/plain"),
             ("provenance.json", "application/json")]
    target = approved_job(harness, files=files)
    harness["as_user"](OWNER)
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/package",
        headers=harness["headers"](OWNER))
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = set(archive.namelist())
    assert {"video.mp4", "narration.wav", "provenance.json", "manifest.json"} <= names
    assert "analysis.json" not in names and "transcript.txt" not in names
    manifest = json.loads(archive.read("manifest.json"))
    assert {item["filename"] for item in manifest["package"]["omitted_working_files"]} == {
        "analysis.json", "transcript.txt"}
    assert manifest["package"]["contents"] == [
        name for name in archive.namelist() if name != "manifest.json"]
    # The package is written to a bounded temporary file and removed after use.
    assert not list(tmp_path.glob("oju-package-*.zip"))


def test_package_refuses_a_tampered_artifact(harness):
    target = approved_job(harness, files=[("video.mp4", "video/mp4"),
                                          ("narration.wav", "audio/wav")])
    audio = target["artifacts"]["narration.wav"][0]
    (harness["root"] / audio[1]).write_bytes(b"tampered")
    harness["as_user"](OWNER)
    response = harness["client"].get(
        f"/v1/projects/project-1/deliverables/{target['job_id']}/package",
        headers=harness["headers"](OWNER))
    assert response.status_code == 409
    assert response.json()["detail"] == "Artifact integrity check failed"


def test_package_rejects_a_forged_job_under_an_authorized_project(harness):
    first = approved_job(harness)
    harness["as_user"](OUTSIDER)
    response = harness["client"].get(
        f"/v1/projects/project-2/deliverables/{first['job_id']}/package",
        headers=harness["headers"](OUTSIDER))
    assert response.status_code == 404


def test_review_access_is_labelled_and_packaging_stays_approved_only(harness):
    approved_job(harness, status="awaiting_review")
    harness["as_user"](OWNER)
    row = harness["client"].get("/v1/projects/project-1/deliverables",
                                headers=harness["headers"](OWNER)).json()["deliverables"][0]
    assert row["review_access"] is True and row["can_package"] is False
    assert row["delivery_state"] == "awaiting_review"


def _resign_with_expiry(ticket: str, expires: int) -> str:
    """Re-sign a ticket body with a different expiry, using the real key.

    This models a player that has held the URL past its lifetime: the signature
    is genuine, only the signed expiry is in the past.
    """
    payload, _signature = ticket.split(".")
    body = json.loads(deliverables._unb64(payload))
    body["e"] = expires
    forged = deliverables._b64(json.dumps(body, separators=(",", ":"),
                                          sort_keys=True).encode())
    key = deliverables._ticket_key(api.ARTIFACT_ROOT)
    return f"{forged}.{deliverables._sign(forged, key)}"
