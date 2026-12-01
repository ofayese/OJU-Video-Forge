"""Self-test for the acceptance harness's corrected Range logic.

Serves the *real* ``app.deliverables.parse_range`` semantics over a local uvicorn
instance with the same header set ``app/api.py::_stream_artifact`` produces, then
runs ``deployments/accept-deliverables.py::range_suite`` against it.

This is a harness test, not a product test: it proves the corrected harness now
(a) derives windows from the real size, (b) treats a valid 416 as a pass, and
(c) catches a genuinely missing Content-Range. No application database, container,
or credential is involved.
"""

from __future__ import annotations

import importlib.util
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app import deliverables  # noqa: E402

FORGE_BODY = bytes(range(256)) * 441  # 112,896 bytes: the real deliverable's order
SPEC = importlib.util.spec_from_file_location(
    "accept_deliverables", ROOT / "deployments" / "accept-deliverables.py")
harness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(harness)

app = FastAPI()
BODY = FORGE_BODY
OMIT_RANGE = {"value": False}


@app.get("/artifact")
def artifact(request: Request):
    range_header = request.headers.get("range")
    try:
        window = deliverables.parse_range(range_header, len(BODY))
    except deliverables.DeliveryError:
        raise HTTPException(416, "Requested range not satisfiable",
                            headers={"Content-Range": f"bytes */{len(BODY)}"}) from None
    headers = {
        "Content-Disposition": deliverables.content_disposition("video.mp4"),
        "Accept-Ranges": "bytes",
        "X-Content-SHA256": "abc",
    }
    if window is None:
        headers["Content-Length"] = str(len(BODY))
        return StreamingResponse(iter([BODY]), media_type="video/mp4", headers=headers)
    start, end = window
    if not OMIT_RANGE["value"]:
        headers["Content-Range"] = f"bytes {start}-{end}/{len(BODY)}"
    headers["Content-Length"] = str(end - start + 1)
    return StreamingResponse(iter([BODY[start:end + 1]]), status_code=206,
                             media_type="video/mp4", headers=headers)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> int:
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}/artifact"
    failures = []

    results, ok = harness.range_suite(url, len(BODY), BODY)
    print(f"correct server -> ok={ok}")
    for entry in results:
        print("  ", entry)
    if not ok:
        failures.append("correct server was rejected by range_suite")

    # A server that drops Content-Range must fail, not pass.
    OMIT_RANGE["value"] = True
    _results, ok_missing = harness.range_suite(url, len(BODY), BODY)
    print(f"server omitting Content-Range -> ok={ok_missing} (expected False)")
    if ok_missing:
        failures.append("range_suite accepted a response with no Content-Range")
    OMIT_RANGE["value"] = False

    # A wrong-size body must fail its byte comparisons.
    _results, ok_short = harness.range_suite(url, len(BODY) + 1, BODY)
    print(f"size mismatch -> ok={ok_short} (expected False)")
    if ok_short:
        failures.append("range_suite accepted a body that does not match the size")

    # The historical defect: canonical-case lookup over dict() returns None.
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/artifact", headers={"Range": "bytes=0-9"})
    resp = conn.getresponse()
    resp.read()
    as_dict = dict(resp.headers)
    conn.close()
    print("dict(headers).get('Content-Range') ->", as_dict.get("Content-Range"),
          "(this is the defect the harness used to report)")
    if harness.header(as_dict, "Content-Range") is None:
        failures.append("case-insensitive header() helper did not find Content-Range")

    server.should_exit = True
    thread.join(timeout=5)
    if failures:
        print("FAIL:", failures)
        return 1
    print("PASS: corrected harness handles size-derived ranges and 416 correctly")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
