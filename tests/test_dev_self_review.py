"""Development-only separation-of-duties exception for narration script approval.

AGENTS.md S9 requires a reviewer who is not the requester. These tests pin the
narrow development exception: it is off by default, development-only, allowlisted
per project, owner-only, explicit, auditable, and it never changes membership,
identity, revision, or evidence validation.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import api
from app.auth import Actor, get_current_actor
from app.config import Settings
from app.core import (
    Audit,
    Base,
    Job,
    MediaAsset,
    Narration,
    NarrationRevision,
    Project,
    ProjectMembership,
    User,
)

ALLOWED_PROJECT = "dev-project"
EDITOR_ID = "owner-akoso"


def make_settings(**overrides):
    values = {
        "app_env": "development",
        "dev_self_review_enabled": True,
        "dev_self_review_projects": [ALLOWED_PROJECT],
        "agents_enabled": False,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def context(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)

    def database():
        with sessions() as db:
            yield db

    api.app.dependency_overrides[api.db_session] = database
    api.app.dependency_overrides[get_current_actor] = lambda: Actor(
        name="akoso", user_id=EDITOR_ID, roles=["viewer"])
    monkeypatch.setattr(api, "dispatch_outbox", lambda job_id: None)
    with sessions() as db:
        db.add_all([
            User(id=EDITOR_ID, username="akoso", password_hash="unused"),
            User(id="other-owner", username="other-owner", password_hash="unused"),
            User(id="reviewer", username="reviewer", password_hash="unused"),
            Project(id=ALLOWED_PROJECT, owner="akoso", name="Development"),
            Project(id="other-project", owner="other-owner", name="Not allowlisted"),
        ])
        db.flush()
        db.add_all([
            ProjectMembership(project_id=ALLOWED_PROJECT, user_id=EDITOR_ID, role="owner"),
            ProjectMembership(project_id="other-project", user_id=EDITOR_ID, role="owner"),
            ProjectMembership(project_id=ALLOWED_PROJECT, user_id="reviewer", role="reviewer"),
            MediaAsset(id="source", project_id=ALLOWED_PROJECT, filename="reset-app-registration.mp4",
                       media_type="video/mp4", size_bytes=12, sha256="a" * 64,
                       storage_key="uploads/source.mp4"),
        ])
        db.commit()
    with TestClient(api.app) as client:
        yield client, sessions
    api.app.dependency_overrides.clear()
    engine.dispose()


def seed(context, project_id=ALLOWED_PROJECT, editor_id=EDITOR_ID, script=None):
    _, sessions = context
    narration_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    with sessions() as db:
        db.add(Job(id=job_id, owner="akoso", owner_principal_kind="user",
                   owner_principal_id=editor_id, project_id=project_id, media_id="source",
                   operation="narrate_existing_video", status="awaiting_review",
                   spec={"narration_id": narration_id, "phase": "analysis"}))
        db.flush()
        db.add(Narration(
            id=narration_id, project_id=project_id, media_id="source",
            source_sha256="a" * 64, stage="awaiting_script_approval", revision=1,
            approved_revision=None, job_id=job_id,
            options={"workflow": "narration", "analysis_mode": "transcript"},
            analysis={"media": {"format": {"duration": "48"}}, "scenes": [],
                      "transcript": {"segments": []}},
        ))
        db.add(NarrationRevision(
            id=str(uuid.uuid4()), narration_id=narration_id, revision=1, editor_id=editor_id,
            script=script or [{"id": "seg-1", "start_ms": 0, "end_ms": 48000,
                               "text": "Reset the app registration.", "evidence": ["manual"]}],
        ))
        db.commit()
    return f"/v1/projects/{project_id}/narrations/{narration_id}"


def approve(client, base, revision=1, decision="approved"):
    return client.post(f"{base}/approval",
                       json={"expected_revision": revision, "decision": decision})


def test_development_self_review_succeeds_when_explicitly_enabled(context, monkeypatch):
    client, sessions = context
    monkeypatch.setattr(api, "get_settings", make_settings)
    base = seed(context)
    response = approve(client, base)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["stage"] == "script_approved"
    assert body["approved_revision"] == 1
    provenance = body["analysis"]["review_provenance"]
    assert provenance == [{
        "policy": "development_self_review", "app_env": "development",
        "project_id": ALLOWED_PROJECT, "actor_user_id": EDITOR_ID,
        "requester_user_id": EDITOR_ID, "revision": 1, "decision": "approved",
        "at": provenance[0]["at"],
    }]
    with sessions() as db:
        row = db.get(Narration, base.rsplit("/", 1)[1])
        revision = db.query(NarrationRevision).filter_by(narration_id=row.id).one()
        assert revision.approved_by == EDITOR_ID
        action = db.query(Audit).filter_by(job_id=row.job_id).one().action
        assert action == "script_approved:1:development_self_review"


def test_development_self_review_requires_explicit_flag(context, monkeypatch):
    client, sessions = context
    monkeypatch.setattr(api, "get_settings",
                        lambda: make_settings(dev_self_review_enabled=False))
    base = seed(context)
    response = approve(client, base)
    assert response.status_code == 403
    assert "must differ from the requester" in response.json()["detail"]
    with sessions() as db:
        row = db.get(Narration, base.rsplit("/", 1)[1])
        assert row.stage == "awaiting_script_approval"
        assert row.approved_revision is None
        assert db.query(Audit).filter_by(job_id=row.job_id, action="script_approved:1").count() == 0


def test_production_self_review_rejected_even_when_flag_set(context, monkeypatch):
    client, sessions = context
    monkeypatch.setattr(api, "get_settings",
                        lambda: make_settings(app_env="production"))
    base = seed(context)
    assert approve(client, base).status_code == 403
    # The test environment is likewise not an approved self-review scope.
    monkeypatch.setattr(api, "get_settings", lambda: make_settings(app_env="test"))
    assert approve(client, base).status_code == 403
    with sessions() as db:
        row = db.get(Narration, base.rsplit("/", 1)[1])
        assert row.stage == "awaiting_script_approval"


def test_unauthorized_or_non_owner_members_cannot_self_review(context, monkeypatch):
    client, _ = context
    monkeypatch.setattr(api, "get_settings", make_settings)
    base = seed(context)
    # A reviewer role is not a permitted narration-approval actor regardless of
    # the development exception (owner/editor only for the narration workflow).
    api.app.dependency_overrides[get_current_actor] = lambda: Actor(
        name="reviewer", user_id="reviewer", roles=["viewer"])
    assert approve(client, base).status_code == 403
    # A non-member is rejected outright, even with the flag enabled.
    api.app.dependency_overrides[get_current_actor] = lambda: Actor(
        name="intruder", user_id="intruder", roles=["viewer"])
    second = seed(context)
    assert approve(client, second).status_code == 404


def test_owner_of_non_allowlisted_project_cannot_self_review(context, monkeypatch):
    client, _ = context
    monkeypatch.setattr(api, "get_settings", make_settings)
    base = seed(context, project_id="other-project", editor_id=EDITOR_ID)
    assert approve(client, base).status_code == 403


def test_self_review_still_requires_current_revision(context, monkeypatch):
    client, sessions = context
    monkeypatch.setattr(api, "get_settings", make_settings)
    base = seed(context)
    assert approve(client, base, revision=2).status_code == 409
    with sessions() as db:
        row = db.get(Narration, base.rsplit("/", 1)[1])
        assert row.stage == "awaiting_script_approval"
        assert row.approved_revision is None


def test_self_review_still_validates_evidence_and_never_auto_approves(context, monkeypatch):
    client, sessions = context
    monkeypatch.setattr(api, "get_settings", make_settings)
    base = seed(context, script=[{"id": "seg-1", "start_ms": 0, "end_ms": 48000,
                                  "text": "Evidence points at a missing frame.",
                                  "evidence": ["frame-that-does-not-exist"]}])
    # Submitting the narration must not have approved anything by itself.
    with sessions() as db:
        row = db.get(Narration, base.rsplit("/", 1)[1])
        assert row.stage == "awaiting_script_approval"
        assert row.approved_revision is None
    assert approve(client, base).status_code == 200
    # An edit with an invalid reference is refused even in the development scope.
    edited = client.put(f"{base}/script", json={
        "expected_revision": 1,
        "segments": [{"id": "seg-1", "start_ms": 0, "end_ms": 48000,
                      "text": "Narrate.", "evidence": ["not-a-real-reference"]}],
    })
    assert edited.status_code == 422
    with sessions() as db:
        row = db.get(Narration, base.rsplit("/", 1)[1])
        assert row.revision == 1


def test_self_review_rejection_is_recorded_without_approval(context, monkeypatch):
    client, sessions = context
    monkeypatch.setattr(api, "get_settings", make_settings)
    base = seed(context)
    response = approve(client, base, decision="rejected")
    assert response.status_code == 200
    body = response.json()
    assert body["stage"] == "script_rejected"
    assert body["approved_revision"] is None
    assert body["analysis"]["review_provenance"][-1]["decision"] == "rejected"
    with sessions() as db:
        row = db.get(Narration, base.rsplit("/", 1)[1])
        actions = {item.action for item in db.query(Audit).filter_by(job_id=row.job_id)}
        assert actions == {"script_rejected:1:development_self_review"}
