"""Local, mocked tests for the Project Deliverables acceptance harness.

These tests never touch the network, never write to a database, and never
handle real credentials. They exercise accept-deliverables.py through a fake
urllib opener and verify:
  * default username is ojutest (never derived from $env:USERNAME),
  * explicit username override,
  * project selection by name and by UUID,
  * incorrect credentials (login 401),
  * unauthorized project (ACCEPTANCE_BLOCKED_PROJECT_ACCESS),
  * missing approved artifacts (Target B cannot complete),
  * correct SHA-256 selection (Target A),
  * secure password handling (password arrives on stdin, never in a report).
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path

DEPLOYMENTS = Path(__file__).resolve().parents[1] / "deployments"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


accept = load_module("accept_deliverables", DEPLOYMENTS / "accept-deliverables.py")

EXPECTED = "7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90"
BASE = "http://127.0.0.1:5173"
PROJ_CD = "proj-counsel-desk"
PROJ_TP1 = "proj-testproject-1"
OTHER = "proj-other"
VIDEO_BYTES = b"x" * 100
VIDEO_SHA = hashlib.sha256(VIDEO_BYTES).hexdigest()


class FakeResp:
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self._body = body if isinstance(body, (bytes, bytearray)) else body.encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


from urllib.parse import parse_qs, urlparse


def make_opener(routes):
    """routes: dict (method, path) -> (status, headers, body) or callable(req)."""
    calls = []

    def opener(req, timeout=None):
        calls.append((req.method, req.full_url, req.data, dict(req.headers)))
        from urllib.parse import urlparse

        path = urlparse(req.full_url).path
        entry = routes.get((req.method, path))
        if entry is None:
            status, headers, body = 404, {}, b"not found"
        elif callable(entry):
            status, headers, body = entry(req)
        else:
            status, headers, body = entry
        return FakeResp(status, headers, body)

    opener.calls = calls
    return opener


def auth_gated(on_auth, on_anon=(401, {}, b"")):
    if isinstance(on_anon, int):
        anon = lambda req: (on_anon, {}, b"")
    elif callable(on_anon):
        anon = on_anon
    else:
        anon = lambda req: on_anon

    def gate(req):
        if req.headers.get("Authorization"):
            return on_auth(req)
        return anon(req)
    return gate


def ticket_response(req, expected="t1"):
    qs = parse_qs(urlparse(req.full_url).query)
    if qs.get("ticket", [""])[0] == expected:
        return (200, {"Content-Type": "video/mp4"}, VIDEO_BYTES)
    return (401, {}, b"unauthorized")


def deliverables_rows(project_id, rows):
    return {"project_id": project_id, "role": "owner",
            "deliverables": rows, "total": len(rows)}


def approved_video_row(job_id, sha, state="approved", filename="video.mp4"):
    return {
        "job_id": job_id,
        "delivery_state": state,
        "product_name": f"product-{job_id}",
        "artifacts": [
            {"id": f"art-{job_id}", "filename": filename,
             "media_type": "video/mp4", "sha256": sha, "size_bytes": len(VIDEO_BYTES)},
            {"id": f"art-audio-{job_id}", "filename": "narration.wav",
             "media_type": "audio/wav", "sha256": "audio-sha", "size_bytes": 10},
        ],
    }


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def happy_routes(project_id, job_id, vid, expect_sha, token):
    """Routes for a fully approvable Target A run."""
    body_zip = make_zip({
        "manifest.json": json.dumps({
            "schema_version": 1,
            "operation": "delivery_package",
            "project_id": project_id,
            "job_id": job_id,
            "review_status": "approved",
            "review": "human-approved",
            "generation": 1,
            "artifacts": [
                {"name": "video.mp4", "sha256": expect_sha,
                 "artifact_id": vid},
            ],
        }).encode(),
        "video.mp4": VIDEO_BYTES,
    })
    return {
        ("POST", "/v1/auth/session"): lambda req: (
            200, {},
            json.dumps({
                "access_token": token,
                "expires_at": "2026-11-30T00:00:00Z",
                "user": {"id": "u1", "username": "ojutest"},
            }).encode(),
        ),
        ("GET", "/v1/auth/session"): auth_gated(
            lambda req: (200, {}, json.dumps({"id": "u1", "username": "ojutest"}).encode())),
        ("GET", "/v1/projects"): auth_gated(
            lambda req: (200, {}, json.dumps([
                {"id": PROJ_CD, "name": "counsel-desk", "role": "owner"},
                {"id": PROJ_TP1, "name": "testproject-1", "role": "viewer"},
            ]).encode())),
        ("GET", f"/v1/projects/{project_id}/deliverables"): auth_gated(
            lambda req: (200, {}, json.dumps(deliverables_rows(project_id, [
                approved_video_row(job_id, expect_sha),
            ])).encode())),
        ("POST", f"/v1/projects/{project_id}/deliverables/{job_id}/access-ticket/{vid}"):
            auth_gated(lambda req: (200, {},
                                    json.dumps({"ticket": f"ticket-{vid}",
                                                "expires_in": 600, "expires_at": "later"}).encode())),
        ("GET", f"/v1/projects/{project_id}/deliverables/{job_id}/preview/{vid}"):
            auth_gated(lambda req: ticket_response(req, expected=f"ticket-{vid}")),
        ("GET", f"/v1/projects/{project_id}/deliverables/{job_id}/artifacts/{vid}"):
            auth_gated(lambda req: (200, {"Content-Type": "video/mp4"}, VIDEO_BYTES), on_anon=401),
        ("GET", f"/v1/projects/{project_id}/deliverables/{job_id}/package"):
            auth_gated(lambda req: (200, {"Content-Type": "application/zip"}, body_zip)),
        ("GET", f"/v1/projects/{project_id}/deliverables/{job_id}"):
            auth_gated(lambda req: (200, {}, b"{}")),
        ("GET", f"/v1/projects/{project_id}/jobs?limit=20"):
            auth_gated(lambda req: (200, {}, b"[]")),
        ("GET", "/v1/projects/deliverables"): auth_gated(lambda req: (401, {}, b"")),
        ("GET", f"/v1/projects/{OTHER}/deliverables"): auth_gated(
            lambda req: (404, {}, b"{}")),
    }


def run(monkeypatch, capsys, args, password="pw-secret-12345", routes=None):
    monkeypatch.setattr(sys, "stdin", io.StringIO(password + "\n"))
    if routes is not None:
        monkeypatch.setattr(accept.urllib.request, "urlopen", make_opener(routes))
    monkeypatch.setattr(sys, "argv", ["accept-deliverables.py", *args])
    code = accept.main()
    out_text = capsys.readouterr().out
    return code, json.loads(out_text)


def test_default_username_is_ojutest(monkeypatch, capsys):
    routes = happy_routes(PROJ_CD, "job-cd", "art-job-cd", VIDEO_SHA, "tok")
    code, out = run(monkeypatch, capsys, ["--project", "counsel-desk",
                                  "--expected-sha256", VIDEO_SHA], routes=routes)
    login_body = json.loads([c[2] for c in accept.urllib.request.urlopen.calls
                             if c[0] == "POST" and c[1].endswith("/v1/auth/session")][0])
    assert login_body["username"] == "ojutest"
    assert accept.DEFAULT_USERNAME == "ojutest"
    assert code == 0
    assert out["checks"]["selection_mode"] == "target-a-registered-hash"
    assert out["checks"]["resolved_project"]["name"] == "counsel-desk"
    assert out["checks"]["mp4_matches_registered"] is True
    assert not out["failures"], out["failures"]


def test_explicit_username_override(monkeypatch, capsys):
    routes = happy_routes(PROJ_CD, "job-cd", "art-job-cd", VIDEO_SHA, "tok")
    routes[("POST", "/v1/auth/session")] = lambda req: (
        200, {}, json.dumps({"access_token": "tok", "user": {"id": "u2",
                                                               "username": "alice"}}).encode())
    routes[("GET", "/v1/auth/session")] = auth_gated(
        lambda req: (200, {}, json.dumps({"id": "u2", "username": "alice"}).encode()))
    code, out = run(monkeypatch, capsys, ["--username", "alice", "--project", "counsel-desk",
                                  "--expected-sha256", VIDEO_SHA], routes=routes)
    login_body = json.loads([c[2] for c in accept.urllib.request.urlopen.calls
                             if c[0] == "POST" and c[1].endswith("/v1/auth/session")][0])
    assert login_body["username"] == "alice"
    assert out["checks"]["authenticated_user"]["username"] == "alice"
    assert code == 0


def test_project_selection_by_uuid(monkeypatch, capsys):
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1,
                                  "--expected-sha256", VIDEO_SHA], routes=routes)
    assert out["checks"]["resolved_project"]["id"] == PROJ_TP1
    assert any(f"/v1/projects/{PROJ_TP1}/deliverables" in c[1]
               for c in accept.urllib.request.urlopen.calls if c[0] == "GET")
    assert code == 0


def test_incorrect_credentials(monkeypatch, capsys):
    routes = {
        ("POST", "/v1/auth/session"): (401, {}, b"Invalid username or password"),
    }
    code, out = run(monkeypatch, capsys, ["--username", "ojutest", "--project", "counsel-desk"],
                    routes=routes, password="wrong")
    assert code == 1
    assert any(f["area"] == "login" for f in out["failures"])
    assert out["checks"]["login_status"] == 401


def test_unauthorized_project_blocked(monkeypatch, capsys):
    routes = {
        ("POST", "/v1/auth/session"): (200, {}, json.dumps({
            "access_token": "tok", "user": {"id": "u1", "username": "ojutest"}}).encode()),
        ("GET", "/v1/auth/session"): auth_gated(
            lambda req: (200, {}, json.dumps({"id": "u1", "username": "ojutest"}).encode())),
        ("GET", "/v1/projects"): auth_gated(
            lambda req: (200, {}, json.dumps([
                {"id": PROJ_CD, "name": "counsel-desk", "role": "owner"},
            ]).encode())),
    }
    code, out = run(monkeypatch, capsys, ["--project", "no-such-project"],
                    routes=routes)
    assert code == 2
    assert out["checks"]["project_access"] == "ACCEPTANCE_BLOCKED_PROJECT_ACCESS"
    assert any("ACCEPTANCE_BLOCKED_PROJECT_ACCESS" in f["detail"]
               for f in out["failures"])
    assert any(f["area"] == "project_access" for f in out["failures"])


def test_identity_mismatch_refused(monkeypatch, capsys):
    routes = {
        ("POST", "/v1/auth/session"): (200, {}, json.dumps({
            "access_token": "tok", "user": {"id": "u1", "username": "ojutest"}}).encode()),
        ("GET", "/v1/auth/session"): auth_gated(
            lambda req: (200, {}, json.dumps({"id": "u9", "username": "akoso"}).encode())),
    }
    code, out = run(monkeypatch, capsys, ["--username", "ojutest", "--project", "counsel-desk"],
                    routes=routes)
    assert code == 1
    assert any(f["area"] == "identity" for f in out["failures"])


def test_target_b_discovered_no_invented_hash(monkeypatch, capsys):
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    # Target B: omit --expected-sha256; selection discovers first approved video.
    code, out = run(monkeypatch, capsys, ["--project", "testproject-1"], routes=routes)
    assert code == 0
    assert out["checks"]["selection_mode"] == "target-b-discovered"
    assert out["checks"]["expected_sha256"] is None
    assert out["checks"]["mp4_matches_registered"] is None
    assert out["checks"]["mp4_matches_registered_applicable"] is False
    assert out["checks"]["mp4_matches_listing"] is True
    assert not out["failures"], out["failures"]


def test_missing_approved_artifacts_reported(monkeypatch, capsys):
    routes = {
        ("POST", "/v1/auth/session"): (200, {}, json.dumps({
            "access_token": "tok", "user": {"id": "u1", "username": "ojutest"}}).encode()),
        ("GET", "/v1/auth/session"): auth_gated(
            lambda req: (200, {}, json.dumps({"id": "u1", "username": "ojutest"}).encode())),
        ("GET", "/v1/projects"): auth_gated(
            lambda req: (200, {}, json.dumps([
                {"id": PROJ_TP1, "name": "testproject-1", "role": "owner"},
            ]).encode())),
        ("GET", f"/v1/projects/{PROJ_TP1}/deliverables"): auth_gated(
            lambda req: (200, {}, json.dumps(deliverables_rows(PROJ_TP1, [])).encode())),
    }
    code, out = run(monkeypatch, capsys, ["--project", "testproject-1"], routes=routes)
    assert code == 2
    assert out["checks"]["selection_mode"] == "target-b-discovered"
    assert any("cannot be completed" in f["detail"] for f in out["failures"])


def test_secure_password_not_reported(monkeypatch, capsys):
    routes = happy_routes(PROJ_CD, "job-cd", "art-job-cd", VIDEO_SHA, "tok")
    code, out = run(monkeypatch, capsys, ["--project", "counsel-desk",
                                      "--password-stdin", "--expected-sha256", VIDEO_SHA], routes=routes)
    assert code == 0
    reports = json.dumps(out)
    assert "pw-secret-12345" not in reports
    assert '"tok"' not in reports  # token value never printed
    # login payload carried the password piped on stdin
    login_body = json.loads([c[2] for c in accept.urllib.request.urlopen.calls
                             if c[0] == "POST" and c[1].endswith("/v1/auth/session")][0])
    assert login_body["password"] == "pw-secret-12345"
