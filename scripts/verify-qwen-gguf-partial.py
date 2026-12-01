#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Non-destructive probe of the existing Qwen Q4_K_M partial: HEAD metadata + prefix check.

Compares the first and last 1 MiB already on disk against byte-ranges fetched from
the pinned revision. Never writes to the partial file.
"""

import hashlib
import sys
from pathlib import Path

import requests

REPO = "Qwen/Qwen2.5-7B-Instruct-GGUF"
REVISION = "bb5d59e06d9551d752d08b292a50eb208b07ab1f"
SHARD1 = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
TARGET_DIR = Path(r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF")

EXPECTED_SIZE = 3993201344
EXPECTED_SHA256 = "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"
CHUNK = 1 << 20


def url(name):
    return f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}"


def main():
    path = TARGET_DIR / SHARD1
    local_size = path.stat().st_size
    print(f"local size      : {local_size}")
    print(f"expected size   : {EXPECTED_SIZE}")
    print(f"fraction        : {local_size / EXPECTED_SIZE:.4%}")

    s = requests.Session()
    s.headers["User-Agent"] = "oju-verify/1.0"

    head = s.head(url(SHARD1), allow_redirects=True, timeout=60)
    print(f"HEAD status     : {head.status_code}")
    print(f"content-length  : {head.headers.get('Content-Length')}")
    print(f"lamma.cpp range : {'accept-ranges=' + str(head.headers.get('Accept-Ranges'))}")
    etag = head.headers.get("ETag") or ""
    print(f"etag            : {etag}")
    print(f"x-linked-etag   : {head.headers.get('X-Linked-Etag')}")
    print(f"x-linked-size   : {head.headers.get('X-Linked-Size')}")

    ranges = {
        "first_1MiB": (0, CHUNK - 1),
        "tail_1MiB": (local_size - CHUNK, local_size - 1),
    }
    all_ok = True
    with path.open("rb") as fh:
        for label, (start, end) in ranges.items():
            fh.seek(start)
            local_bytes = fh.read(end - start + 1)
            local_digest = hashlib.sha256(local_bytes).hexdigest()

            resp = s.get(
                url(SHARD1),
                headers={"Range": f"bytes={start}-{end}"},
                allow_redirects=True,
                timeout=120,
            )
            remote_bytes = resp.content
            remote_digest = hashlib.sha256(remote_bytes).hexdigest()
            ok = local_digest == remote_digest and len(local_bytes) == len(remote_bytes)
            all_ok = all_ok and ok
            print()
            print(f"[{label}] range={start}-{end} status={resp.status_code}")
            print(f"  local  bytes={len(local_bytes)} sha256={local_digest}")
            print(f"  remote bytes={len(remote_bytes)} sha256={remote_digest}")
            print(f"  MATCH={ok}")

    print()
    print(f"PREFIX_VERIFIED={all_ok}")
    return 0 if all_ok else 2


if __name__ == "__main__":
    sys.exit(main())
