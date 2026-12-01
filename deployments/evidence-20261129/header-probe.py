"""Independent, read-only header probe for Project Deliverables.

Uses http.client (raw bytes, no urllib header object) against both the frontend
origin (nginx proxy) and, optionally, a direct API origin. Reads one JSON line
from stdin: {"username": ..., "password": ..., "origins": [...]} - the probe logs
in itself, so the session token never leaves this process. The password is not
printed and becomes unreachable immediately after login.

Read-only: GETs plus POST /access-ticket (which only mints a short-lived ticket).

    python deployments/evidence-20261129/header-probe.py < payload.json
"""

from __future__ import annotations

import hashlib
import http.client
import json
import sys
import urllib.parse

PROJECT = "2f7db182-5237-40d9-b001-4009e97263e6"
JOB = "0a23e9e8-7b51-4099-85a6-cf374d2f478c"
ARTIFACT = "90ca7a3d-6eaa-41f8-a5ab-34d7b80d4d1f"


def call(origin, method, path, *, headers=None, body=None):
    host, _, port = origin.replace("http://", "").partition(":")
    conn = http.client.HTTPConnection(host, int(port or 80), timeout=120)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, resp.getheaders(), raw
    finally:
        conn.close()


def hdrs(pairs):
    """Case-folded view, used only to print what arrived."""
    return {k.lower(): v for k, v in pairs}


def probe(origin, token):
    """Header + range checks for one origin (nginx or direct API)."""
    out = {"origin": origin}
    auth = {"Authorization": f"Bearer {token}"} if token else {}
    base = f"/v1/projects/{PROJECT}/deliverables"

    status, _pairs, body = call(origin, "GET", base, headers=auth)
    listing = json.loads(body) if status == 200 else {}
    row = next((r for r in listing.get("deliverables", [])
                if r.get("job_id") == JOB), None)
    video = next((a for a in (row or {}).get("artifacts", [])
                  if a.get("id") == ARTIFACT), None)
    size = (video or {}).get("size_bytes")
    out["listing_status"] = status
    out["video_size_bytes"] = size

    # --- full MP4 download headers
    s, p, b = call(origin, "GET", f"{base}/{JOB}/artifacts/{ARTIFACT}", headers=auth)
    h = hdrs(p)
    out["mp4"] = {
        "status": s, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(),
        "impersonation_warning": h.get("x-impersonation-warning"),
        "content_type": h.get("content-type"),
        "content_disposition": h.get("content-disposition"),
        "accept_ranges": h.get("accept-ranges"),
        "content_length": h.get("content-length"),
        "all_interesting": {k: v for k, v in h.items()
                            if k in ("content-type", "content-disposition", "accept-ranges",
                                     "content-length", "content-range", "cache-control")},
    }

    # --- package headers
    s, p, b = call(origin, "GET", f"{base}/{JOB}/package", headers=auth)
    h = hdrs(p)
    out["package"] = {
        "status": s, "bytes": len(b),
        "content_type": h.get("content-type"),
        "content_disposition": h.get("content-disposition"),
    }

    # --- preview ticket + range probe
    s, p, b = call(origin, "POST", f"{base}/{JOB}/access-ticket/{ARTIFACT}",
                   headers={**auth, "Content-Length": "0"}, body=b"")
    out["ticket_status"] = s
    ticket = json.loads(b).get("ticket") if s in (200, 201) else None
    if not ticket:
        return out
    pv = f"{base}/{JOB}/preview/{ARTIFACT}?ticket={urllib.parse.quote(ticket)}"

    cases = []
    if size:
        cases = [
            ("first_4k", "bytes=0-4095"),
            ("middle", f"bytes={size // 2}-{size // 2 + 4095}"),
            ("near_end", f"bytes={max(0, size - 4096)}-"),
            ("suffix", "bytes=-4096"),
            ("unsatisfiable", f"bytes={size}-{size + 1023}"),
            ("start_past_end", f"bytes={size + 10}-"),
        ]
    whole_s, whole_p, whole_b = call(origin, "GET", pv)
    out["preview_full"] = {
        "status": whole_s, "bytes": len(whole_b),
        "sha256": hashlib.sha256(whole_b).hexdigest(),
        "content_type": hdrs(whole_p).get("content-type"),
        "content_disposition": hdrs(whole_p).get("content-disposition"),
        "accept_ranges": hdrs(whole_p).get("accept-ranges"),
    }
    results = []
    for name, rng in cases:
        s, p, b = call(origin, "GET", pv, headers={"Range": rng})
        h = hdrs(p)
        entry = {"case": name, "range": rng, "status": s, "bytes": len(b),
                 "content_range": h.get("content-range"),
                 "content_length": h.get("content-length"),
                 "accept_ranges": h.get("accept-ranges"),
                 "content_type": h.get("content-type"),
                 "content_disposition": h.get("content-disposition")}
        # byte equality with the same window of the whole file
        cr = h.get("content-range")
        if s == 206 and cr and not rng.startswith("bytes=-") and cr.startswith("bytes "):
            span = cr.split()[1]
            start_s, end_s = span.split("/")[0].split("-")
            entry["bytes_match_whole"] = b == whole_b[int(start_s):int(end_s) + 1]
        elif s == 206 and rng.startswith("bytes=-"):
            entry["bytes_match_tail"] = b == whole_b[-4096:]
        elif s == 206 and rng.endswith("-"):
            start = int(rng.split("=")[1].split("-")[0])
            entry["bytes_match_whole"] = b == whole_b[start:]
        results.append(entry)
    out["ranges"] = results
    return out


def main() -> int:
    payload = json.loads(sys.stdin.readline())
    password = payload.get("password", "")
    origins = payload.get("origins", [])
    if not origins:
        print(json.dumps({"error": "no origins"}, indent=2))
        return 2
    body = json.dumps({"username": payload.get("username", "ojutest"),
                       "password": password}).encode()
    password = ""
    status, _pairs, raw = call(origins[0], "POST", "/v1/auth/session",
                               headers={"Content-Type": "application/json"}, body=body)
    if status != 200:
        print(json.dumps({"error": f"login -> {status}"}, indent=2))
        return 2
    token = json.loads(raw)["access_token"]
    results = {"origins": []}
    for origin in origins:
        results["origins"].append(probe(origin, token))
    token = ""
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
