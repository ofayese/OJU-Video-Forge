"""Provision hexgrad/Kokoro-82M into a model directory at one pinned revision.

Acquisition is a plain HTTPS download of individual files at an immutable
revision. Nothing upstream is executed, and no floating tag or ``main`` branch is
ever requested: every file is recorded with its SHA-256 in ``provisioning.json``,
which the runtime reads to report the model revision in provenance.

The default output layout matches what the worker expects when the directory is
mounted read-only at ``/models/kokoro``:

    <dir>/kokoro-v1_0.pth
    <dir>/config.json
    <dir>/voices/<voice>.pt
    <dir>/provisioning.json

Usage:
    python scripts/provision_kokoro.py --model-dir /path/to/kokoro
    python scripts/provision_kokoro.py --model-dir ... --verify   # re-check hashes only

This writes model weights and must never target a path inside the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

REPO_ID = "hexgrad/Kokoro-82M"
# Immutable commit revision. Never replace with a tag or a branch name.
REVISION = "f3ff3571791e39611d31c381e3a41a3af07b4987"
LICENSE = "apache-2.0"
WEIGHTS = "kokoro-v1_0.pth"
SUPPORT_FILES = ("config.json", "README.md", "VOICES.md")
VOICES = ("af_heart", "af_bella", "af_nicole", "am_michael", "bf_emma")
MANIFEST = "provisioning.json"


def _files() -> list[str]:
    return [WEIGHTS, *SUPPORT_FILES, *[f"voices/{voice}.pt" for voice in VOICES]]


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _download(relative: str, timeout: float) -> bytes:
    url = f"https://huggingface.co/{REPO_ID}/resolve/{REVISION}/{relative}"
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read()


def provision(model_dir: Path, timeout: float) -> int:
    if "OJU-Video-Forge" in str(model_dir.resolve()):
        print("Refusing to write model weights inside the repository.", file=sys.stderr)
        return 2
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "voices").mkdir(exist_ok=True)
    manifest = {"repo_id": REPO_ID, "revision": REVISION, "license": LICENSE,
                "source": f"https://huggingface.co/{REPO_ID}", "files": {}}
    for relative in _files():
        payload = _download(relative, timeout)
        digest = _sha256(payload)
        destination = model_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        manifest["files"][relative] = {"sha256": digest, "bytes": len(payload)}
        print(f"{relative}\t{len(payload)}\t{digest}")
    (model_dir / MANIFEST).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"manifest\t{model_dir / MANIFEST}")
    return 0


def verify(model_dir: Path) -> int:
    manifest_path = model_dir / MANIFEST
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {manifest_path}: {exc}", file=sys.stderr)
        return 2
    problems = 0
    if manifest.get("revision") != REVISION:
        print(f"revision mismatch: {manifest.get('revision')} != {REVISION}", file=sys.stderr)
        problems += 1
    for relative, expected in sorted(manifest.get("files", {}).items()):
        path = model_dir / relative
        if not path.is_file():
            print(f"missing: {relative}", file=sys.stderr)
            problems += 1
            continue
        actual = _sha256(path.read_bytes())
        if actual != expected.get("sha256"):
            print(f"hash mismatch: {relative}", file=sys.stderr)
            problems += 1
    if not problems:
        print(f"OK: {len(manifest.get('files', {}))} files match revision {REVISION}")
    return 0 if problems == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--verify", action="store_true",
                        help="Re-hash an existing directory instead of downloading.")
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args()
    model_dir = Path(args.model_dir)
    return verify(model_dir) if args.verify else provision(model_dir, args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
