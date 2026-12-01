#!/usr/bin/env python
"""Read-only: fetch authoritative LFS metadata (ETag / X-Linked-Etag / size) for both
shards from the resolve endpoint at the pinned revision, and cross-check the
huggingface_hub file metadata for the lfs oid.

Downloads no model payload bytes.
"""

import sys

import requests

REPO = "Qwen/Qwen2.5-7B-Instruct-GGUF"
PINNED = "bb5d59e06d9551d752d08b292a50eb208b07ab1f"
SHARDS = [
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
]


def main():
    s = requests.Session()
    s.headers["User-Agent"] = "oju-acquisition-verify/1.0"

    for name in SHARDS:
        url = f"https://huggingface.co/{REPO}/resolve/{PINNED}/{name}"
        head = s.head(url, allow_redirects=False, timeout=60)
        print(f"\n== {name} ==")
        print(f"  HEAD status        : {head.status_code}")
        print(f"  location           : {(head.headers.get('Location') or '')[:120]}")
        print(f"  x-linked-size      : {head.headers.get('X-Linked-Size')}")
        print(f"  x-linked-etag      : {head.headers.get('X-Linked-Etag')}")
        print(f"  etag               : {head.headers.get('ETag')}")

        tree = s.get(
            f"https://huggingface.co/api/models/{REPO}/tree/{PINNED}",
            params={"recursive": "true"},
            timeout=60,
        )
        tree.raise_for_status()
        for entry in tree.json():
            if entry["path"] != name:
                continue
            lfs = entry.get("lfs") or {}
            print(f"  tree.size          : {entry.get('size')}")
            print(f"  tree.lfs.oid       : {lfs.get('oid')}")
            print(f"  tree.lfs.size      : {lfs.get('size')}")
            print(f"  tree.lfs.ptr       : {lfs.get('pointerSize')}")

        # Range probe: ask for the first byte only, proves resume is supported.
        r = s.get(url, headers={"Range": "bytes=0-0"}, allow_redirects=True, timeout=60)
        print(f"  range probe        : {r.status_code} "
              f"content-range={r.headers.get('Content-Range')} "
              f"accept-ranges={r.headers.get('Accept-Ranges')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
