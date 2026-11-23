#!/usr/bin/env python
"""Read-only: resolve the pinned revision and authoritative file metadata for the
two Qwen2.5-7B-Instruct Q4_K_M shards straight from the Hugging Face API.

Writes nothing, downloads no model bytes.
"""

import sys

import requests
from huggingface_hub import HfApi

REPO = "Qwen/Qwen2.5-7B-Instruct-GGUF"
PINNED = "bb5d59e06d9551d752d08b292a50eb208b07ab1f"
WANTED = {
    "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf",
    "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf",
}


def main():
    api = HfApi()
    info = api.model_info(REPO, revision=PINNED, files_metadata=True)
    print(f"repo           : {info.id}")
    print(f"requested rev  : {PINNED}")
    print(f"resolved sha   : {info.sha}")
    print(f"license tag    : {info.cardData.get('license') if info.cardData else None}")
    print(f"gated          : {info.gated}")
    print(f"private        : {info.private}")

    print("\n== siblings of interest ==")
    found = 0
    for sib in info.siblings:
        if sib.rfilename in WANTED:
            found += 1
            lfs = sib.lfs
            print(f"{sib.rfilename}")
            print(f"  size   : {sib.size}")
            print(f"  lfs oid: {lfs.get('oid') if lfs else None}")
            print(f"  lfs sz : {lfs.get('size') if lfs else None}")
            print(f"  lfs ptr: {lfs.get('pointerSize') if lfs else None}")
    if found != len(WANTED):
        print(f"!! only {found}/{len(WANTED)} target files listed at this revision")

    # Independent cross-check: the raw file-tree endpoint + license file.
    print("\n== tree (paths only, up to 1000) ==")
    tree = requests.get(
        f"https://huggingface.co/api/models/{REPO}/tree/{PINNED}?recursive=true",
        timeout=60,
    )
    tree.raise_for_status()
    names = sorted(entry["path"] for entry in tree.json())
    for name in names:
        if "q4_k_m" in name.lower():
            print(f"  {name}")
    print(f"  total files at revision: {len(names)}")
    print(f"  LICENSE in tree: {'LICENSE' in names}")

    if "LICENSE" in names:
        lic = requests.get(
            f"https://huggingface.co/{REPO}/resolve/{PINNED}/LICENSE", timeout=60
        )
        print("\n== LICENSE (first 3 lines) ==")
        for line in lic.text.splitlines()[:3]:
            print(f"  {line}")
        print(f"  license http status: {lic.status_code}, bytes: {len(lic.content)}")

    readme = requests.get(
        f"https://huggingface.co/{REPO}/raw/{PINNED}/README.md", timeout=60
    )
    print("\n== README front-matter ==")
    inside = False
    for line in readme.text.splitlines():
        if line.strip() == "---":
            print(f"  {line}")
            if inside:
                break
            inside = True
            continue
        if inside:
            print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
