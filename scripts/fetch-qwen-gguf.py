#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Resumable acquisition of the two Qwen2.5-7B-Instruct Q4_K_M GGUF shards.

Resumes the existing partial shard 1 with an HTTP Range request (the file on disk
was verified to be a byte-exact prefix of the pinned revision before this runs),
downloads shard 2, then verifies both against the upstream LFS SHA256.

Never deletes or overwrites existing bytes. Re-running after an interruption
continues from the current on-disk length.
"""

import hashlib
import sys
import time
from pathlib import Path

import requests

REPO = "Qwen/Qwen2.5-7B-Instruct-GGUF"
REVISION = "bb5d59e06d9551d752d08b292a50eb208b07ab1f"
TARGET_DIR = Path(r"C:\ProgramData\OJU Video Forge\models\qwen2.5-7B-Instruct-GGUF")

ARTIFACTS = [
    {
        "name": "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
        "size": 3993201344,
        "sha256": "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db",
    },
    {
        "name": "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
        "size": 689872288,
        "sha256": "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a",
    },
]

CHUNK = 8 << 20
MAX_ATTEMPTS = 12


def url(name):
    return f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}"


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def resume(name, expected_size):
    path = TARGET_DIR / name
    attempt = 0
    while True:
        have = path.stat().st_size if path.exists() else 0
        if have > expected_size:
            raise SystemExit(f"{name}: on-disk size {have} exceeds expected {expected_size}")
        if have == expected_size:
            return path
        if attempt >= MAX_ATTEMPTS:
            raise SystemExit(f"{name}: giving up after {MAX_ATTEMPTS} stalled attempts at {have} bytes")
        attempt += 1
        headers = {"Range": f"bytes={have}-"} if have else {}
        print(f"  {name}: requesting from byte {have} (attempt {attempt})", flush=True)
        try:
            with requests.get(url(name), headers=headers, stream=True, timeout=(30, 300)) as resp:
                if resp.status_code not in (200, 206):
                    raise RuntimeError(f"HTTP {resp.status_code}")
                if have and resp.status_code == 200:
                    raise RuntimeError(
                        "server ignored Range request; refusing to overwrite existing data"
                    )
                mode = "ab" if have and resp.status_code == 206 else "wb"
                written = 0
                started = time.time()
                with path.open(mode) as fh:
                    for block in resp.iter_content(chunk_size=CHUNK):
                        if block:
                            fh.write(block)
                            written += len(block)
                print(
                    f"    +{written} bytes in {time.time() - started:.1f}s "
                    f"-> {path.stat().st_size}/{expected_size}",
                    flush=True,
                )
        except Exception as exc:  # keep the partial, retry from the new offset
            print(f"    interrupted: {exc}", flush=True)
            time.sleep(min(30, 2 * attempt))


def main():
    TARGET_DIR.mkdir(parents=True, exist_ok=True)
    ok = True
    for artifact in ARTIFACTS:
        print(f"fetching {artifact['name']}")
        path = resume(artifact["name"], artifact["size"])
        actual_size = path.stat().st_size
        print(f"  hashing {artifact['name']} ...", flush=True)
        actual_sha = sha256_file(path)
        size_ok = actual_size == artifact["size"]
        sha_ok = actual_sha == artifact["sha256"]
        ok = ok and size_ok and sha_ok
        print(f"  size {actual_size} expected {artifact['size']} match={size_ok}")
        print(f"  sha256 {actual_sha}")
        print(f"  sha256 expected {artifact['sha256']} match={sha_ok}")
    print()
    print(f"ALL_VERIFIED={ok}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
