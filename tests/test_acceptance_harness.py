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


class CaseInsensitive(dict):
    """Minimal stand-in for ``email.message.Message`` header lookup."""

    def get(self, name, default=None):
        for key, value in self.items():
            if str(key).lower() == str(name).lower():
                return value
        return default


class FakeResp:
    def __init__(self, status, headers, body):
        self.status = status
        # http.client returns email.message.Message: lookups are case-insensitive.
        self.headers = CaseInsensitive(headers)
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


def media_response(req, *, body=VIDEO_BYTES, media_type="video/mp4",
                   disposition="inline; filename=\"video.mp4\"", omit_range=False):
    """A correct range-capable media response, mirroring app/api.py.

    Uses the real ``parse_range`` so the fixture cannot drift from the product's
    range contract. Header names are **lowercase**, exactly as uvicorn/Starlette
    send them, so a canonical-case lookup in the harness fails here too.
    ``omit_range`` simulates a genuinely broken server so a test can prove the
    harness reports it.
    """
    from app import deliverables

    header = req.headers.get("Range") if hasattr(req, "headers") else None
    try:
        window = deliverables.parse_range(header, len(body))
    except deliverables.DeliveryError:
        return (416, {"content-range": f"bytes */{len(body)}"}, b"range not satisfiable")
    headers = {"content-type": media_type, "content-disposition": disposition,
               "accept-ranges": "bytes"}
    if window is None:
        headers["content-length"] = str(len(body))
        return (200, headers, body)
    start, end = window
    headers["content-length"] = str(end - start + 1)
    if not omit_range:
        headers["content-range"] = f"bytes {start}-{end}/{len(body)}"
    return (206, headers, body[start:end + 1])


def media_gate(on_media, expected_ticket="t1"):
    """Authorize a media request by bearer *or* by the ticket query parameter.

    A ``<video>`` element sends no Authorization header, so the ticket path must
    be exercised; the earlier fixture only checked the bearer and therefore
    silently answered 401 to every preview request.
    """
    def gate(req):
        qs = parse_qs(urlparse(req.full_url).query)
        if req.headers.get("Authorization"):
            return on_media(req)
        if qs.get("ticket", [""])[0] == expected_ticket:
            return on_media(req)
        return (401, {}, b"unauthorized")
    return gate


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


def happy_routes(project_id, job_id, vid, expect_sha, token, *, omit_range=False,
                 package_body=None, manifest_override=None):
    """Routes for a fully approvable Target A run.

    The fake server implements the *correct* HTTP contract (inline preview,
    Accept-Ranges, 206 + Content-Range, 416 + ``bytes */size``), so a passing run
    proves the harness reads headers case-insensitively and derives ranges from
    the real size. ``omit_range``/``package_body``/``manifest_override`` let a
    test inject a genuine defect.
    """
    manifest = {
        "schema_version": 1,
        "operation": "delivery_package",
        "project_id": project_id,
        "job_id": job_id,
        "review_status": "approved",
        "review": "human-approved",
        "generation": 1,
        "artifacts": [
            {"name": "video.mp4", "sha256": expect_sha, "artifact_id": vid},
        ],
    }
    manifest.update(manifest_override or {})
    body_zip = package_body if package_body is not None else make_zip({
        "manifest.json": json.dumps(manifest).encode(),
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
            media_gate(lambda req: media_response(req, omit_range=omit_range),
                       expected_ticket=f"ticket-{vid}"),
        ("GET", f"/v1/projects/{project_id}/deliverables/{job_id}/artifacts/{vid}"):
            auth_gated(lambda req: media_response(
                req, disposition='attachment; filename="video.mp4"'), on_anon=401),
        ("GET", f"/v1/projects/{project_id}/deliverables/{job_id}/package"):
            auth_gated(lambda req: (200, {
                "content-type": "application/zip",
                "content-disposition": 'attachment; filename="oju-deliverable-x.zip"',
            }, body_zip)),
        ("GET", f"/v1/jobs/{job_id}"): auth_gated(lambda req: (200, {}, b"{}")),
        ("GET", f"/v1/jobs/{job_id}/reviews"): auth_gated(lambda req: (200, {}, b"[]")),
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


# ---------------------------------------------------------------------------
# Corrected acceptance behaviour: header casing, size-derived ranges, and the
# false failures the 2026-11-29 run reported for a correct API.
# ---------------------------------------------------------------------------


def test_headers_are_read_case_insensitively(monkeypatch, capsys):
    """A correct 206 must be reported with its Content-Range, not `null`.

    The deployed API sends lowercase header names; ``dict(headers).get(
    "Content-Range")`` is None for a header that is present. The harness must not
    repeat that mistake.
    """
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1], routes=routes)
    assert code == 0, out["failures"]
    checks = out["checks"]
    assert checks["mp4_disposition"] == 'attachment; filename="video.mp4"'
    assert checks["package_disposition"].startswith('attachment; filename="oju-deliverable-')
    assert checks["play_disposition"].startswith("inline;")
    assert checks["seek_all_valid"] is True


def test_range_windows_are_derived_from_artifact_size(monkeypatch, capsys):
    """No fixed offset may exceed the sample: 416 is only for a *negative* test."""
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1], routes=routes)
    assert code == 0, out["failures"]
    results = {entry["case"]: entry for entry in out["checks"]["seek_results"]}
    positives = [name for name in results if not name.startswith(("unsatisfiable", "suffix_zero"))
                 and name != "malformed_header"]
    for name in positives:
        assert results[name]["status"] in (200, 206), (name, results[name])
        assert results[name]["bytes_match"] is True, name
    for name in ("unsatisfiable_start", "unsatisfiable_open", "suffix_zero"):
        assert results[name]["status"] == 416, (name, results[name])
        assert results[name]["content_range"] == f"bytes */{len(VIDEO_BYTES)}"
    assert results["malformed_header"]["status"] == 200


def test_small_artifact_does_not_fail_playback(monkeypatch, capsys):
    """A ~100-byte sample is playable; the old >1 MiB threshold was wrong."""
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1], routes=routes)
    assert code == 0, out["failures"]
    assert out["ui_steps"]["4_play_video"] is True
    assert out["checks"]["play_sha256"] == VIDEO_SHA


def test_absent_audio_and_captions_are_not_failures(monkeypatch, capsys):
    """A timeline render has no narration WAV/SRT; that is expected, not a defect."""
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    listing_row = approved_video_row("job-tp1", VIDEO_SHA)
    listing_row["artifacts"] = [a for a in listing_row["artifacts"]
                                if a["media_type"] == "video/mp4"]
    routes[("GET", f"/v1/projects/{PROJ_TP1}/deliverables")] = auth_gated(
        lambda req: (200, {}, json.dumps(deliverables_rows(PROJ_TP1, [listing_row])).encode()))
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1], routes=routes)
    assert code == 0, out["failures"]
    assert out["ui_steps"]["7_download_audio"] == "not_applicable"
    assert out["ui_steps"]["8_download_subtitles"] == "not_applicable"
    assert out["ui_steps"]["11_overall_api_workflow"] is True


def test_flat_package_is_not_flagged_as_not_nested(monkeypatch, capsys):
    """The package is flat by design; the old 'single root folder' check inverted."""
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1], routes=routes)
    assert code == 0, out["failures"]
    assert out["checks"]["package_is_flat"] is True
    assert out["checks"]["package_entries"] == ["manifest.json", "video.mp4"]


def test_missing_content_range_is_reported_as_a_failure(monkeypatch, capsys):
    """The harness must still fail a server that genuinely omits Content-Range."""
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok",
                          omit_range=True)
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1], routes=routes)
    assert code == 2
    assert any(f["area"] == "seek" for f in out["failures"])
    assert out["checks"]["seek_all_valid"] is False


def test_tampered_package_is_reported(monkeypatch, capsys):
    """A manifest that does not match the archived bytes must fail the run."""
    routes = happy_routes(PROJ_TP1, "job-tp1", "art-job-tp1", VIDEO_SHA, "tok")
    bad_zip = make_zip({
        "manifest.json": json.dumps({
            "schema_version": 1, "project_id": PROJ_TP1, "job_id": "job-tp1",
            "artifacts": [{"name": "video.mp4", "sha256": "0" * 64,
                           "artifact_id": "art-job-tp1"}],
        }).encode(),
        "video.mp4": b"different bytes",
    })
    routes[("GET", f"/v1/projects/{PROJ_TP1}/deliverables/job-tp1/package")] = auth_gated(
        lambda req: (200, {"Content-Type": "application/zip"}, bad_zip))
    code, out = run(monkeypatch, capsys, ["--project", PROJ_TP1], routes=routes)
    assert code == 2
    assert out["checks"]["manifest_mismatches"]
    assert any(f["area"] == "package" for f in out["failures"])
