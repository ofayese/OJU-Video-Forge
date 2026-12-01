"""Reproduce the wire-level header casing of a Starlette StreamingResponse.

Read-only and local: starts a throwaway uvicorn server on 127.0.0.1 with an
ephemeral port, issues one range request with http.client, prints the exact
header names as received. No application code, database, or container involved.
"""

import socket
import threading
import time

import uvicorn
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

BODY = b"0123456789" * 10

app = FastAPI()


@app.get("/range")
def ranged():
    def gen():
        yield BODY[0:10]

    return StreamingResponse(
        gen(),
        status_code=206,
        media_type="video/mp4",
        headers={
            "Content-Disposition": 'inline; filename="video.mp4"',
            "Content-Range": f"bytes 0-9/{len(BODY)}",
            "Content-Length": "10",
            "Accept-Ranges": "bytes",
            "X-Content-SHA256": "abc",
        },
    )


@app.get("/plain")
def plain():
    return {"ok": True}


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

    import http.client

    for path, extra in (("/range", {"Range": "bytes=0-9"}), ("/plain", {})):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", path, headers=extra)
        resp = conn.getresponse()
        resp.read()
        raw = resp.getheaders()
        conn.close()
        print(path, resp.status)
        for name, value in raw:
            print(f"  wire: {name!r}: {value!r}")
        as_dict = dict(resp.headers)
        print("  dict() keys:", list(as_dict))
        print("  dict.get('Content-Disposition') ->", repr(as_dict.get("Content-Disposition")))
        print("  dict.get('content-disposition') ->", repr(as_dict.get("content-disposition")))
        print("  Message.get('Content-Disposition') ->", repr(resp.headers.get("Content-Disposition")))
        print("  Message.get('Content-Range') ->", repr(resp.headers.get("Content-Range")))

    server.should_exit = True
    thread.join(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
