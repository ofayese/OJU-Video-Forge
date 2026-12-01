"""Read-only check: can this account see the narrated-video project?

Signs in with a credential piped on stdin (never an argument), then reports which
projects are visible and whether the original narrated-video project is among
them. It does not request membership, approve anything, or read artifacts when
access is absent.

    python deployments/evidence-20261129/project-access-check.py   (password on stdin)
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5173"
NARRATED_PROJECT = "fa2300f6-2704-4d9b-9c6d-4e6f390261a3"
NARRATED_SHA = "7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90"


def call(method, path, token=None, data=None):
    req = urllib.request.Request(BASE + path, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        req.data = data
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def main() -> int:
    username = sys.argv[1] if len(sys.argv) > 1 else "ojutest"
    password = sys.stdin.readline().rstrip("\r\n")
    status, body = call("POST", "/v1/auth/session",
                        data=json.dumps({"username": username, "password": password}).encode())
    password = ""
    out: dict = {"username": username, "login_status": status}
    if status != 200:
        out["error"] = "login failed"
        print(json.dumps(out, indent=2))
        return 1
    token = json.loads(body)["access_token"]
    status, body = call("GET", "/v1/projects", token)
    projects = json.loads(body) if status == 200 else []
    out["visible_projects"] = [{"id": p["id"], "name": p["name"], "role": p.get("role")}
                               for p in projects]
    ids = {p["id"] for p in projects}
    out["narrated_project_visible"] = NARRATED_PROJECT in ids
    if NARRATED_PROJECT in ids:
        status, body = call("GET",
                            f"/v1/projects/{NARRATED_PROJECT}/deliverables?limit=500", token)
        out["narrated_listing_status"] = status
        listing = json.loads(body) if status == 200 else {}
        rows = listing.get("deliverables", [])
        out["narrated_deliverable_count"] = len(rows)
        matches = []
        for row in rows:
            for artifact in row.get("artifacts", []):
                if artifact.get("sha256") == NARRATED_SHA:
                    matches.append({
                        "job_id": row["job_id"],
                        "delivery_state": row.get("delivery_state"),
                        "artifact_id": artifact["id"],
                        "filename": artifact["filename"],
                        "artifact_names": sorted(a["filename"] for a in row.get("artifacts", [])),
                    })
        out["registered_video_matches"] = matches
    token = ""
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
