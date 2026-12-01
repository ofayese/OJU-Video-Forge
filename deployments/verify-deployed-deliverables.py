"""Read-only verification of the DEPLOYED deliverables API.

Uses a bearer token supplied by the caller (a real user session). Performs only
GET requests plus one POST that mints a short-lived access ticket for an artifact
the caller may already read. It never writes to the database, never approves,
never regenerates media, and never prints the token.

The target project is configurable (UUID or name) and is resolved from the
authenticated account's visible projects; the caller cannot silently verify a
project they cannot see.

Prints a JSON result to stdout.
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

DEFAULT_BASE_URL = "http://127.0.0.1:5173"
DEFAULT_PROJECT = "fa2300f6-2704-4d9b-9c6d-4e6f390261a3"
EXPECTED_VIDEO_SHA256 = "7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90"
CONTAMINATED_NARRATION = "c597c93a-6e01-46b3-b30f-15351b482bd5"
CONTAMINATED_JOB = "3c6cbe2a-7a8e-466f-aec4-5c44b10d101f"


def header(headers, name):
    """Case-insensitive header read.

    HTTP header names are case-insensitive, but ``dict(response.headers)`` keeps
    whatever case arrived. Uvicorn/Starlette emit lowercase names, so looking up
    "Content-Disposition" in a dict copy returns None for a header that is
    present. This helper is the only supported way to read a response header.
    """
    if headers is None:
        return None
    lowered = name.lower()
    for key, value in dict(headers).items():
        if str(key).lower() == lowered:
            return value
    return None


def call(method, path, *, base_url=DEFAULT_BASE_URL, token=None,
         range_header=None, data=None, timeout=60):
    req = urllib.request.Request(base_url + path, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if range_header:
        req.add_header("Range", range_header)
    if data is not None:
        req.data = data
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, resp.headers, body
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()


def resolve_project(projects, project_arg):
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
    ap.add_argument("--token", required=True)
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL)
    ap.add_argument("--project", default=DEFAULT_PROJECT,
                    help="Project UUID or name to verify against")
    ap.add_argument("--expected-sha256", default=EXPECTED_VIDEO_SHA256,
                    help="Expected video SHA-256; omit to disable the registered-hash comparison")
    ap.add_argument("--out-dir", default=".")
    args = ap.parse_args()

    base_url = args.base_url.rstrip("/")
    token = args.token.strip()
    results: dict = {"checks": {}}
    c = results["checks"]

    # ---- 0. resolve the target project from the caller's visible projects ----
    status, _h, body = call("GET", "/v1/projects", base_url=base_url, token=token)
    c["projects_status"] = status
    projects = json.loads(body) if status == 200 else []
    if not isinstance(projects, list):
        projects = []
    c["accessible_projects"] = [
        {"id": p.get("id"), "name": p.get("name"), "role": p.get("role")}
        for p in projects
    ]
    if status != 200:
        results["error"] = f"GET /v1/projects -> {status}"
        print(json.dumps(results, indent=2))
        return 3

    selected = resolve_project(projects, args.project)
    if selected is None:
        results["error"] = (
            f"ACCEPTANCE_BLOCKED_PROJECT_ACCESS: project {args.project!r} is not "
            "in the authenticated account's accessible project set"
        )
        c["project_access"] = "ACCEPTANCE_BLOCKED_PROJECT_ACCESS"
        print(json.dumps(results, indent=2))
        return 3
    project_id = selected["id"]
    c["project_access"] = "granted"
    c["resolved_project"] = {
        "id": selected.get("id"),
        "name": selected.get("name"),
        "role": selected.get("role"),
    }

    # ---- 1. listing ----
    status, _h, body = call("GET", f"/v1/projects/{project_id}/deliverables",
                            base_url=base_url, token=token)
    c["listing_status"] = status
    listing = json.loads(body) if status == 200 else {}
    rows = listing.get("deliverables", [])
    c["listing_total"] = listing.get("total")
    c["role"] = listing.get("role")
    c["deliverable_jobs"] = [r.get("job_id") for r in rows]
    c["delivery_states"] = {r.get("job_id"): r.get("delivery_state") for r in rows}

    # ---- 2. contaminated exclusion ----
    blob = json.dumps(listing)
    c["contaminated_narration_absent"] = CONTAMINATED_NARRATION not in blob
    c["contaminated_job_absent"] = CONTAMINATED_JOB not in blob

    target = next((r for r in rows
                   if r.get("delivery_state") == "approved" or r.get("delivery_ready")), None)
    if target is None:
        results["error"] = "no approved deliverable in listing"
        print(json.dumps(results, indent=2))
        return 3
    c["target_job"] = target.get("job_id")

    artifacts = target.get("artifacts") or []
    by_name = {a.get("filename"): a for a in artifacts}
    c["artifact_names"] = sorted(by_name)

    def aid(name):
        a = by_name.get(name)
        return a.get("id") if a else None

    video = next((a for a in artifacts if a.get("media_type") == "video/mp4"), None)
    if not video:
        results["error"] = "no video artifact"
        print(json.dumps(results, indent=2))
        return 3
    vid = video["id"]
    job = target["job_id"]

    # ---- 3. download MP4 and hash it ----
    status, hdrs, data = call("GET",
        f"/v1/projects/{project_id}/deliverables/{job}/artifacts/{vid}", token,
        base_url=base_url, timeout=300)
    c["mp4_status"] = status
    c["mp4_bytes"] = len(data)
    c["mp4_sha256"] = hashlib.sha256(data).hexdigest()
    c["mp4_expected_sha256"] = args.expected_sha256 or None
    c["mp4_matches_registered"] = (
        c["mp4_sha256"] == args.expected_sha256) if args.expected_sha256 else None
    c["mp4_matches_listing"] = c["mp4_sha256"] == video.get("sha256")
    c["mp4_content_type"] = header(hdrs, "Content-Type")
    c["mp4_disposition"] = header(hdrs, "Content-Disposition")
    c["mp4_accept_ranges"] = header(hdrs, "Accept-Ranges")
    with open(f"{args.out_dir}/delivered-video.mp4", "wb") as fh:
        fh.write(data)

    # ---- 4. range requests, derived from the real size ----
    # Content-Range/Content-Length are read case-insensitively (see header()).
    span = max(1, min(65536, len(data) // 4))
    status, hdrs, chunk = call("GET",
        f"/v1/projects/{project_id}/deliverables/{job}/artifacts/{vid}", token,
        base_url=base_url, range_header=f"bytes=0-{span - 1}")
    c["range_status"] = status
    c["range_bytes"] = len(chunk)
    c["range_content_range"] = header(hdrs, "Content-Range")
    c["range_content_length"] = header(hdrs, "Content-Length")
    c["range_is_partial"] = status == 206
    c["range_bytes_match"] = chunk == data[:span]
    past_end_status, past_end_hdrs, _b = call("GET",
        f"/v1/projects/{project_id}/deliverables/{job}/artifacts/{vid}", token,
        base_url=base_url, range_header=f"bytes={len(data)}-")
    c["unsatisfiable_status"] = past_end_status
    c["unsatisfiable_content_range"] = header(past_end_hdrs, "Content-Range")

    # ---- 5. ticket then preview using the ticket (the browser playback path) ----
    status, _h, body = call("POST",
        f"/v1/projects/{project_id}/deliverables/{job}/access-ticket/{vid}", token,
        base_url=base_url, data=b"", timeout=30)
    c["ticket_status"] = status
    ticket = json.loads(body) if status in (200, 201) else {}
    c["ticket_keys"] = sorted(ticket.keys())
    url = ticket.get("url")
    if url:
        ticket_value = ticket.get("ticket", "")
        c["ticket_accepted_without_session"] = None
        for suffix in ("?ticket=" + urllib.parse.quote(ticket_value),):
            req = urllib.request.Request(base_url + url + suffix)
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    c["preview_status"] = resp.status
                    c["preview_bytes"] = len(resp.read())
                    c["ticket_accepted_without_session"] = True
            except urllib.error.HTTPError as exc:
                c["preview_status"] = exc.code
                c["ticket_accepted_without_session"] = False
        # A tampered ticket must be refused (signature check actually runs).
        tampered = ticket_value[:-4] + ("AAAA" if not ticket_value.endswith("AAAA") else "BBBB")
        req = urllib.request.Request(base_url + url + "?ticket=" + urllib.parse.quote(tampered))
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                c["tampered_ticket_status"] = resp.status
        except urllib.error.HTTPError as exc:
            c["tampered_ticket_status"] = exc.code
        c["tampered_ticket_rejected"] = c["tampered_ticket_status"] in (401, 403, 404)
        # A ticket for a different artifact must not authorize this one.
        other = next((a["id"] for a in artifacts
                      if a["id"] != vid and a.get("media_type") == "audio/wav"), None)
        if other:
            status, _h, body = call("POST",
                f"/v1/projects/{project_id}/deliverables/{job}/access-ticket/{other}", token,
                base_url=base_url, data=b"", timeout=30)
            if status in (200, 201):
                other_ticket = json.loads(body).get("ticket", "")
                req = urllib.request.Request(base_url + url + "?ticket=" + urllib.parse.quote(other_ticket))
                try:
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        c["cross_artifact_ticket_status"] = resp.status
                except urllib.error.HTTPError as exc:
                    c["cross_artifact_ticket_status"] = exc.code
                c["cross_artifact_ticket_rejected"] = c["cross_artifact_ticket_status"] in (401, 403, 404)

    # ---- 6. package ----
    status, hdrs, data = call("GET",
        f"/v1/projects/{project_id}/deliverables/{job}/package", token,
        base_url=base_url, timeout=180)
    c["package_status"] = status
    c["package_bytes"] = len(data)
    c["package_content_type"] = header(hdrs, "Content-Type")
    c["package_disposition"] = header(hdrs, "Content-Disposition")
    if status == 200:
        with open(f"{args.out_dir}/delivered-package.zip", "wb") as fh:
            fh.write(data)
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = sorted(zf.namelist())
        c["package_entries"] = names
        manifest_name = next((n for n in names if n.endswith("manifest.json")), None)
        if manifest_name:
            manifest = json.loads(zf.read(manifest_name))
            c["manifest_keys"] = sorted(manifest.keys())
            c["manifest_operation"] = manifest.get("operation")
            c["manifest_job_id"] = manifest.get("job_id")
            c["manifest_project_id"] = manifest.get("project_id")
            c["manifest_review_status"] = manifest.get("review_status")
            entries = manifest.get("artifacts") or []
            listed = {e.get("name"): e.get("sha256") for e in entries if e.get("name")}
            c["manifest_listed"] = sorted(listed)
            verified, mismatched, unchecked = 0, [], []
            for n in names:
                if n == manifest_name or n.endswith("/"):
                    continue
                base = n.split("/")[-1]
                expect = listed.get(n) or listed.get(base)
                if not expect:
                    unchecked.append(base)
                    continue
                actual = hashlib.sha256(zf.read(n)).hexdigest()
                if actual == expect:
                    verified += 1
                else:
                    mismatched.append(base)
            c["manifest_entries_verified"] = verified
            c["manifest_mismatches"] = mismatched
            c["manifest_unlisted_files"] = unchecked
            video_in_pkg = next((n for n in names if n.endswith("video.mp4")), None)
            if video_in_pkg:
                c["package_video_sha256"] = hashlib.sha256(zf.read(video_in_pkg)).hexdigest()
                if args.expected_sha256:
                    c["package_video_matches_registered"] = (
                        c["package_video_sha256"] == args.expected_sha256)

    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
