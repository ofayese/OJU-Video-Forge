"""Complete post-deployment acceptance for Project Deliverables.

Credential handling
-------------------
The operator types the password into Windows' own hidden prompt
(`Read-Host -AsSecureString` in `deployments/run-acceptance.ps1`). It is
converted to a .NET string in-process and passed to this script as
`--password-stdin`, i.e. written to the child's stdin pipe. It therefore never
appears in:
  * shell history (it is never typed at a prompt that records history),
  * process arguments (only the flag name is on the command line),
  * the child's environment (not passed via env vars),
  * any log or report (nothing in this script prints it).

The application username is an explicit parameter (default `ojutest`). It is
never derived from the Windows account (`$env:USERNAME`); the Windows identity
and the OJU application identity are different.

A short-lived session token is created by the API and is discarded at process
exit. It is never written to disk, never printed, and never put in a URL that is
echoed. Requests to the preview endpoint carry a *ticket* (not the session) and
even that is not printed.

Everything here is read-only against the application: GETs plus POSTs that only
mint short-lived access tickets. Nothing writes a database row, approves
anything, regenerates media, or mutates an artifact.

Acceptance targets
------------------
Target A - Existing approved narration (counsel-desk):
  The operator supplies --expected-sha256
  (7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90) and the
  approved narrated video is selected by that registered hash.

Target B - ojutest development project (testproject-1):
  --expected-sha256 is omitted. The approved narrated video is discovered from
  the authenticated project listing and no hash is invented. If no approved
  narrated video exists, the full narrated-video acceptance cannot yet be
  completed there and is reported as such.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REGISTERED_VIDEO_SHA256 = (
    "7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90"
)
BLOCKED_PROJECT_ACCESS = "ACCEPTANCE_BLOCKED_PROJECT_ACCESS"
DEFAULT_BASE_URL = "http://127.0.0.1:5173"
DEFAULT_USERNAME = "ojutest"
DEFAULT_PROJECT = "counsel-desk"
CONTAMINATED_NARRATION = "c597c93a-6e01-46b3-b30f-15351b482bd5"
CONTAMINATED_JOB = "3c6cbe2a-7a8e-466f-aec4-5c44b10d101f"
# A different project the caller must not see; used only as a cross-project
# isolation probe. The caller's access to it is verified, not assumed.
OTHER_PROJECT = "028afed6-2fbf-450d-a85d-8efb2f0d710c"


def raw(method, path, *, base_url=DEFAULT_BASE_URL, token=None, ticket=None,
        range_header=None, data=None, timeout=90):
    req = urllib.request.Request(base_url + path, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if ticket:
        req.add_header("X-Delivery-Ticket", ticket)
    if range_header:
        req.add_header("Range", range_header)
    if data is not None:
        req.data = data
        if not req.has_header("Content-Type"):
            req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()
    except Exception as exc:  # connection refused, timeout, ...
        return 0, {}, str(exc).encode()


def resolve_project(projects, project_arg):
    """Resolve ``project_arg`` (UUID or name) against the visible project set.

    Returns the matching project dict, or None when the project is not in the
    authenticated account's accessible set.
    """
    for p in projects:
        if p.get("id") == project_arg:
            return p
    folded = project_arg.casefold()
    for p in projects:
        if p.get("name", "").casefold() == folded:
            return p
    return None


def video_of(row):
    return next((a for a in (row.get("artifacts") or [])
                 if a.get("media_type") == "video/mp4"), None)


def art_of(artifacts, *, media_type=None, filename=None):
    for a in artifacts:
        if media_type and a.get("media_type") == media_type:
            return a
        if filename and a.get("filename") == filename:
            return a
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL)
    ap.add_argument("--username", default=DEFAULT_USERNAME,
                    help="Application account username (never derived from $env:USERNAME)")
    ap.add_argument("--project", default=DEFAULT_PROJECT,
                    help="Project UUID or name to accept against")
    ap.add_argument("--expected-sha256", default=None,
                    help="Optional expected video SHA-256 (Target A). Omit for Target B discovery.")
    ap.add_argument("--password-stdin", action="store_true",
                    help="read the password from stdin")
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    base_url = args.base_url.rstrip("/")
    username = args.username

    password = sys.stdin.readline().rstrip("\r\n") if args.password_stdin else ""

    out: dict = {"checks": {}, "failures": [], "ui_steps": {}}
    c = out["checks"]

    def fail(area, detail):
        out["failures"].append({"area": area, "detail": detail})

    # ---------------------------------------------------------------- 0. auth
    status, _h, body = raw("POST", "/v1/auth/session", base_url=base_url,
                           data=json.dumps({"username": username,
                                            "password": password}).encode(),
                           )
    password = ""
    c["login_status"] = status
    if status != 200:
        fail("login", f"POST /v1/auth/session -> {status}")
        print(json.dumps(out, indent=2))
        return 1
    session = json.loads(body)
    token = session["access_token"]
    c["login_user"] = session.get("user", {})
    c["login_token_len_ok"] = len(token) > 20

    # ------------------------------------------------- 1. authenticated identity
    status, _h, body = raw("GET", "/v1/auth/session", base_url=base_url, token=token)
    c["identity_status"] = status
    if status != 200:
        fail("identity", f"GET /v1/auth/session -> {status}")
        print(json.dumps(out, indent=2))
        return 1
    identity = json.loads(body)
    c["authenticated_user"] = identity
    authenticated_username = identity.get("username", "")
    if authenticated_username.casefold() != username.casefold():
        fail("identity",
             f"authenticated as {authenticated_username!r}, not {username!r}; "
             "refusing to continue under a different account")
        print(json.dumps(out, indent=2))
        return 1

    # ------------------------------------------------- 2. visible projects
    status, _h, body = raw("GET", "/v1/projects", base_url=base_url, token=token)
    c["projects_status"] = status
    if status != 200:
        fail("projects", f"GET /v1/projects -> {status}")
        print(json.dumps(out, indent=2))
        return 1
    projects = body and json.loads(body)
    if not isinstance(projects, list):
        projects = []
    c["accessible_projects"] = [
        {"id": p.get("id"), "name": p.get("name"), "role": p.get("role")}
        for p in projects
    ]
    c["accessible_project_count"] = len(projects)

    # ----------------------------------------------- 3. resolve + authorize project
    selected = resolve_project(projects, args.project)
    if selected is None:
        fail("project_access",
             f"{BLOCKED_PROJECT_ACCESS}: project {args.project!r} is not in the "
             "authenticated account's accessible project set")
        c["project_access"] = BLOCKED_PROJECT_ACCESS
        c["resolved_project"] = None
        print(json.dumps(out, indent=2))
        return 2
    project_id = selected["id"]
    c["project_access"] = "granted"
    c["resolved_project"] = {
        "id": selected.get("id"),
        "name": selected.get("name"),
        "role": selected.get("role"),
    }
    out["ui_steps"]["1_open_project"] = True
    out["ui_steps"]["2_view_deliverables"] = False

    # --------------------------------------------- 4. deliverables listing
    status, _h, body = raw("GET",
        f"/v1/projects/{project_id}/deliverables", base_url=base_url, token=token)
    c["listing_status"] = status
    listing = json.loads(body) if status == 200 else {}
    if status != 200:
        fail("listing", f"GET deliverables -> {status}")
        print(json.dumps(out, indent=2))
        return 1
    rows_raw = listing if isinstance(listing, list) else listing.get("deliverables", [])
    rows = rows_raw if isinstance(rows_raw, list) else []
    c["role"] = listing.get("role") if isinstance(listing, dict) else None
    c["total"] = (listing.get("total") if isinstance(listing, dict) else None) or len(rows)
    out["ui_steps"]["2_view_deliverables"] = status == 200 and len(rows) > 0

    blob = json.dumps(listing)
    c["contaminated_narration_absent"] = CONTAMINATED_NARRATION not in blob
    c["contaminated_job_absent"] = CONTAMINATED_JOB not in blob
    if not c["contaminated_narration_absent"]:
        fail("containment", "contaminated narration appears in listing")

    approved = [r for r in rows if r.get("delivery_state") == "approved"]
    c["approved_count"] = len(approved)
    c["all_states"] = {r.get("job_id"): r.get("delivery_state") for r in rows}
    c["approved_products"] = {r.get("job_id"): r.get("product_name") for r in approved}

    # ----------------------------------------------- 5. select acceptance target
    expected_sha256 = args.expected_sha256
    if expected_sha256:
        target = next((r for r in approved
                       if (video_of(r) or {}).get("sha256") == expected_sha256), None)
        c["selection_mode"] = "target-a-registered-hash"
        c["target_selected_by"] = "video artifact sha256 match"
    else:
        target = next((r for r in approved if video_of(r)), None)
        c["selection_mode"] = "target-b-discovered"
        c["target_selected_by"] = "first approved deliverable with a video artifact"

    c["expected_sha256"] = expected_sha256
    if target is None:
        if expected_sha256:
            fail("listing", "no approved deliverable whose video matches the expected sha256")
        else:
            fail("listing",
                 "no approved narrated video in project; full narrated-video "
                 "acceptance cannot be completed without an approved artifact")
        c["target_job"] = None
        print(json.dumps(out, indent=2))
        return 2
    job = target["job_id"]
    c["target_job"] = job
    c["target_title"] = (target.get("product_name") or target.get("operation")
                         or target.get("job_id"))

    artifacts = target.get("artifacts") or []
    c["artifact_names"] = sorted(a.get("filename") for a in artifacts)
    video = video_of(target)
    if video is None:
        fail("listing", "approved deliverable has no video/mp4 artifact")
        print(json.dumps(out, indent=2))
        return 1
    vid = video["id"]
    out["ui_steps"]["3_locate_approved_video"] = video.get("filename") == "video.mp4"

    # ------------------------------------------------------- 6. preview/play
    status, _h, body = raw("POST",
        f"/v1/projects/{project_id}/deliverables/{job}/access-ticket/{vid}",
        base_url=base_url, token=token, data=b"")
    c["ticket_status"] = status
    ticket = json.loads(body) if status in (200, 201) else {}
    c["ticket_keys"] = sorted(ticket.keys())
    c["ticket_ttl_seconds"] = ticket.get("expires_in")
    c["ticket_expires_at"] = ticket.get("expires_at")
    preview_url = f"/v1/projects/{project_id}/deliverables/{job}/preview/{vid}"
    c["preview_route"] = preview_url
    if ticket.get("ticket"):
        pstatus, phdr, pbody = raw("GET", preview_url + "?ticket=" + urllib.parse.quote(ticket["ticket"]),
                                   base_url=base_url, timeout=120)
        c["play_status"] = pstatus
        c["play_bytes"] = len(pbody)
        c["play_content_type"] = phdr.get("Content-Type")
        out["ui_steps"]["4_play_video"] = pstatus in (200, 206) and len(pbody) > 1_000_000
        # seek: several disjoint windows
        seeks = []
        for start in (0, 500_000, 1_500_000):
            s2, h2, b2 = raw("GET", preview_url + "?ticket=" + urllib.parse.quote(ticket["ticket"]),
                             base_url=base_url,
                             range_header=f"bytes={start}-{start+65535}", timeout=60)
            seeks.append({"start": start, "status": s2,
                          "bytes": len(b2),
                          "content_range": h2.get("Content-Range")})
        c["seek_results"] = seeks
        out["ui_steps"]["5_seek"] = all(s["status"] in (200, 206) and s["bytes"] > 0 for s in seeks)
        # invalid / tampered ticket
        bad = ticket["ticket"][:-6] + "XXXXXX"
        bs, _h, _b = raw("GET", preview_url + "?ticket=" + urllib.parse.quote(bad), base_url=base_url, timeout=30)
        c["tampered_ticket_status"] = bs
        c["tampered_ticket_rejected"] = bs in (401, 403, 404)
        if not c["tampered_ticket_rejected"]:
            fail("ticket", f"tampered ticket not rejected (status {bs})")
        # missing ticket entirely
        ns, _h, _b = raw("GET", preview_url, base_url=base_url, timeout=30)
        c["no_ticket_status"] = ns
        c["no_ticket_rejected"] = ns in (401, 403, 404)
        if not c["no_ticket_rejected"]:
            fail("ticket", f"preview without ticket not rejected (status {ns})")
        # cross-artifact ticket
        audio = art_of(artifacts, media_type="audio/wav")
        if audio:
            s3, _h, b3 = raw("POST",
                f"/v1/projects/{project_id}/deliverables/{job}/access-ticket/{audio['id']}",
                base_url=base_url, token=token, data=b"")
            if s3 in (200, 201):
                at = json.loads(b3)["ticket"]
                xs, _h, _b = raw("GET", preview_url + "?ticket=" + urllib.parse.quote(at), base_url=base_url, timeout=30)
                c["cross_artifact_ticket_status"] = xs
                c["cross_artifact_ticket_rejected"] = xs in (401, 403, 404)
                if not c["cross_artifact_ticket_rejected"]:
                    fail("ticket", f"cross-artifact ticket accepted (status {xs})")

    # ------------------------------------------------------- 7. MP4 download
    status, hdrs, data = raw("GET",
        f"/v1/projects/{project_id}/deliverables/{job}/artifacts/{vid}",
        base_url=base_url, token=token, timeout=300)
    c["mp4_status"] = status
    c["mp4_bytes"] = len(data)
    c["mp4_sha256"] = hashlib.sha256(data).hexdigest()
    c["mp4_expected_sha256"] = expected_sha256
    c["mp4_content_type"] = hdrs.get("Content-Type")
    c["mp4_disposition"] = hdrs.get("Content-Disposition")
    c["mp4_matches_listing"] = c["mp4_sha256"] == video.get("sha256")
    if expected_sha256:
        c["mp4_matches_registered"] = c["mp4_sha256"] == expected_sha256
        c["mp4_matches_registered_applicable"] = True
    else:
        c["mp4_matches_registered"] = None
        c["mp4_matches_registered_applicable"] = False
    with open(f"{args.out_dir}/delivered-video.mp4", "wb") as fh:
        fh.write(data)
    out["ui_steps"]["6_download_mp4"] = status == 200 and (
        c["mp4_matches_registered"] if c["mp4_matches_registered_applicable"]
        else c["mp4_matches_listing"])
    if expected_sha256 and not c["mp4_matches_registered"]:
        fail("integrity", f"MP4 sha256 {c['mp4_sha256']} != expected {expected_sha256}")

    # --------------------------------------------------- 8. audio + subtitles
    audio = art_of(artifacts, media_type="audio/wav")
    if audio:
        s, h, b = raw("GET",
            f"/v1/projects/{project_id}/deliverables/{job}/artifacts/{audio['id']}",
            base_url=base_url, token=token, timeout=180)
        c["audio_status"] = s
        c["audio_bytes"] = len(b)
        c["audio_content_type"] = h.get("Content-Type")
        c["audio_sha256"] = hashlib.sha256(b).hexdigest()
        c["audio_listed_sha256"] = audio.get("sha256")
        c["audio_matches_listing"] = c["audio_sha256"] == audio.get("sha256")
        with open(f"{args.out_dir}/delivered-narration.wav", "wb") as fh:
            fh.write(b)
        out["ui_steps"]["7_download_audio"] = s == 200 and c["audio_matches_listing"]
    else:
        c["audio_status"] = "no audio/wav artifact"

    subs = {}
    for name in ("narration.srt", "narration.vtt", "captions.srt", "captions.vtt"):
        a = art_of(artifacts, filename=name)
        if not a:
            continue
        s, h, b = raw("GET",
            f"/v1/projects/{project_id}/deliverables/{job}/artifacts/{a['id']}",
            base_url=base_url, token=token, timeout=60)
        subs[name] = {"status": s, "bytes": len(b), "content_type": h.get("Content-Type"),
                      "sha256": hashlib.sha256(b).hexdigest(),
                      "matches_listing": hashlib.sha256(b).hexdigest() == a.get("sha256"),
                      "head": b[:80].decode("utf-8", "replace").replace("\r", "\\r").replace("\n", "\\n")}
        with open(f"{args.out_dir}/delivered-{name}", "wb") as fh:
            fh.write(b)
    c["subtitles"] = subs
    out["ui_steps"]["8_download_subtitles"] = bool(subs) and all(
        v["status"] == 200 and v["matches_listing"] for v in subs.values())

    # ------------------------------------------------------------ 9. package
    status, hdrs, data = raw("GET",
        f"/v1/projects/{project_id}/deliverables/{job}/package",
        base_url=base_url, token=token, timeout=300)
    c["package_status"] = status
    c["package_bytes"] = len(data)
    c["package_content_type"] = hdrs.get("Content-Type")
    c["package_disposition"] = hdrs.get("Content-Disposition")
    if status != 200:
        fail("package", f"GET package -> {status}")
        out["ui_steps"]["9_download_zip"] = False
    else:
        with open(f"{args.out_dir}/delivered-package.zip", "wb") as fh:
            fh.write(data)
        out["ui_steps"]["9_download_zip"] = True
        zf = zipfile.ZipFile(io.BytesIO(data))
        infos = zf.infolist()
        names = sorted(i.filename for i in infos)
        c["package_entries"] = names
        # path traversal / absolute paths
        traversal = [n for n in names
                     if n.startswith("/") or ".." in n.split("/") or "\\" in n or ":" in n]
        c["path_traversal_entries"] = traversal
        if traversal:
            fail("package", f"path traversal entries: {traversal}")
        # zip-slip via extracted names
        c["all_entries_nested_under_one_root"] = len({n.split("/")[0] for n in names}) == 1
        manifest_name = next((n for n in names if n.endswith("manifest.json")), None)
        if not manifest_name:
            fail("package", "manifest.json missing")
        else:
            manifest = json.loads(zf.read(manifest_name))
            c["manifest_keys"] = sorted(manifest.keys())
            c["manifest_schema_version"] = manifest.get("schema_version")
            c["manifest_operation"] = manifest.get("operation")
            c["manifest_project_matches"] = manifest.get("project_id") == project_id
            c["manifest_job_matches"] = manifest.get("job_id") == job
            c["manifest_review_status"] = manifest.get("review_status")
            c["manifest_review"] = manifest.get("review")
            c["manifest_generation"] = manifest.get("generation")
            if not c["manifest_project_matches"]:
                fail("package", "manifest project_id mismatch")
            if not c["manifest_job_matches"]:
                fail("package", "manifest job_id mismatch")
            entries = manifest.get("artifacts") or []
            listed = {e.get("name"): e for e in entries if e.get("name")}
            c["manifest_listed"] = sorted(listed)
            verified, mismatched, unchecked = 0, [], []
            for i in infos:
                if i.filename == manifest_name or i.filename.endswith("/"):
                    continue
                base = i.filename.split("/")[-1]
                e = listed.get(i.filename) or listed.get(base)
                if not e:
                    unchecked.append(base)
                    continue
                actual = hashlib.sha256(zf.read(i.filename)).hexdigest()
                if actual == e.get("sha256"):
                    verified += 1
                else:
                    mismatched.append({"name": base, "actual": actual,
                                       "manifest": e.get("sha256")})
            c["manifest_entries_verified"] = verified
            c["manifest_mismatches"] = mismatched
            c["manifest_unlisted_files"] = unchecked
            if mismatched:
                fail("package", f"{len(mismatched)} manifest hash mismatch(es)")
            # the manifest must not list artifacts from any other job
            foreign = [e.get("name") for e in entries
                       if e.get("artifact_id") and e.get("artifact_id") not in
                       {a["id"] for a in artifacts}]
            c["manifest_foreign_artifacts"] = foreign
            if foreign:
                fail("package", f"manifest references foreign artifacts: {foreign}")
            vp = next((n for n in names if n.endswith("video.mp4")), None)
            if vp:
                c["package_video_sha256"] = hashlib.sha256(zf.read(vp)).hexdigest()
                if expected_sha256:
                    c["package_video_matches_registered"] = (
                        c["package_video_sha256"] == expected_sha256)
                    if not c["package_video_matches_registered"]:
                        fail("package", "packaged video sha256 != registered")
                else:
                    c["package_video_matches_registered"] = None
            # contaminated ids must not appear anywhere in the archive
            archive_blob = b""
            for n in names:
                archive_blob += n.encode()
                if not n.endswith("/"):
                    archive_blob += zf.read(n)
            c["package_contaminated_narration_absent"] = (
                CONTAMINATED_NARRATION.encode() not in archive_blob)
            c["package_contaminated_job_absent"] = (
                CONTAMINATED_JOB.encode() not in archive_blob)

    # -------------------------------------------- 10. history / provenance view
    history_ok = False
    for path in (f"/v1/projects/{project_id}/deliverables/{job}",
                 f"/v1/projects/{project_id}/jobs?limit=20"):
        s, _h, b = raw("GET", path, base_url=base_url, token=token, timeout=30)
        if s == 200:
            history_ok = True
            c.setdefault("history_probe", {})[path] = s
    c["provenance_in_listing"] = bool(target.get("provenance") or target.get("review"))
    out["ui_steps"]["10_history_and_provenance"] = history_ok or c["provenance_in_listing"]

    # ------------------------------------------------- 11. authorization checks
    s, _h, _b = raw("GET", f"/v1/projects/{project_id}/deliverables", base_url=base_url)
    c["unauth_listing_status"] = s
    s2, _h, _b = raw("GET",
        f"/v1/projects/{project_id}/deliverables/{job}/artifacts/{vid}", base_url=base_url)
    c["unauth_download_status"] = s2
    if s != 401 or s2 != 401:
        fail("authz", f"unauthenticated access not refused ({s}/{s2})")

    s3, _h, b3 = raw("GET", f"/v1/projects/{OTHER_PROJECT}/deliverables", base_url=base_url, token=token)
    c["cross_project_listing_status"] = s3
    c["cross_project_listing_body"] = b3[:200].decode("utf-8", "replace")
    s4, _h, _b = raw("GET",
        f"/v1/projects/{OTHER_PROJECT}/deliverables/{job}/artifacts/{vid}", base_url=base_url, token=token)
    c["cross_project_artifact_status"] = s4
    if s4 not in (403, 404):
        fail("authz", f"cross-project artifact access returned {s4}")

    # static bypass through the frontend origin
    bypass = {}
    for p in ("/artifacts/video.mp4", "/artifacts/projects/", "/static/video.mp4",
              f"/deliverables/{job}/artifacts/{vid}"):
        s5, h5, b5 = raw("GET", p, base_url=base_url)
        ctype = h5.get("Content-Type", "")
        bypass[p] = {"status": s5, "content_type": ctype, "bytes": len(b5),
                     "served_media": "video" in ctype}
    c["static_bypass"] = bypass
    if any(v["served_media"] for v in bypass.values()):
        fail("static", "frontend served an artifact statically")

    # ---------------------------------------------------------------- finish
    token = ""
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2)
    print(json.dumps(out, indent=2))
    return 0 if not out["failures"] else 2


if __name__ == "__main__":
    sys.exit(main())
