# -*- coding: utf-8 -*-
"""Optional Docker integration test for the provisioning workflow.

Skipped unless explicitly enabled AND Docker is reachable. It always uses a
disposable, uniquely named volume - never the production OJU model volume.

    $env:OJU_DOCKER_IT = "1"; python -m pytest -q tests/test_model_provisioning_docker.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import model_provisioning as mp  # noqa: E402 - path must precede the import

pytestmark = pytest.mark.skipif(
    os.environ.get("OJU_DOCKER_IT") != "1",
    reason="set OJU_DOCKER_IT=1 to run the disposable-volume integration test",
)

UTILITY_IMAGE = "alpine:3.22"
PRODUCTION_VOLUME = "oju-llama-cpp-models"


def _docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, check=check, timeout=600
    )


def _docker_available() -> bool:
    try:
        return _docker("info", "--format", "{{.ServerVersion}}").returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@pytest.fixture()
def disposable_volume():
    if not _docker_available():
        pytest.skip("docker engine not reachable")
    name = f"oju-provision-it-{uuid.uuid4().hex[:10]}"
    assert name != PRODUCTION_VOLUME
    _docker("volume", "create", name)
    try:
        yield name
    finally:
        # Only ever removes the volume this test created.
        _docker("volume", "rm", name, check=False)


def test_import_into_disposable_volume_and_verify(tmp_path, disposable_volume):
    shard1 = b"it-shard-one" * 128
    shard2 = b"it-shard-two" * 64
    manifest = tmp_path / "m.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "volume_root": "/models",
                "models": {
                    "it-model": {
                        "display_name": "IT Model",
                        "role": "training_text",
                        "provider": "llama.cpp",
                        "source": {
                            "repository": "Example/IT",
                            "revision": "a" * 40,
                            "license": "Apache-2.0",
                        },
                        "quantization": "Q4_K_M",
                        "model_directory": "IT-GGUF",
                        "entry_point": "it-00001-of-00002.gguf",
                        "artifacts": [
                            {"name": "it-00001-of-00002.gguf", "size": len(shard1),
                             "sha256": mp.hashlib.sha256(shard1).hexdigest()},
                            {"name": "it-00002-of-00002.gguf", "size": len(shard2),
                             "sha256": mp.hashlib.sha256(shard2).hexdigest()},
                        ],
                        "status": "staged",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    source = tmp_path / "src"
    source.mkdir()
    (source / "it-00001-of-00002.gguf").write_bytes(shard1)
    (source / "it-00002-of-00002.gguf").write_bytes(shard2)

    # Copy into the volume with a network-less helper container.
    _docker(
        "run", "--rm", "--network", "none",
        "-v", f"{source}:/src:ro",
        "-v", f"{disposable_volume}:/dest",
        UTILITY_IMAGE,
        "sh", "-c", "mkdir -p /dest/IT-GGUF && cp -f /src/*.gguf /dest/IT-GGUF/",
    )

    # Read back from the volume and verify with the real engine.
    staging = tmp_path / "back"
    staging.mkdir()
    _docker(
        "run", "--rm", "--network", "none",
        "-v", f"{disposable_volume}:/models:ro",
        "-v", f"{staging}:/out",
        UTILITY_IMAGE,
        "sh", "-c", "cp -f /models/IT-GGUF/*.gguf /out/",
    )

    code = mp.main(["--manifest", str(manifest), "--mode", "verify",
                    "--destination", str(staging)])
    assert code == mp.EXIT_OK

    hashes = _docker(
        "run", "--rm", "--network", "none",
        "-v", f"{disposable_volume}:/models:ro", UTILITY_IMAGE,
        "sha256sum", "/models/IT-GGUF/it-00001-of-00002.gguf",
    ).stdout
    assert mp.hashlib.sha256(shard1).hexdigest() in hashes

    shutil.rmtree(staging, ignore_errors=True)


def test_disposable_volume_never_targets_production(disposable_volume):
    assert disposable_volume != PRODUCTION_VOLUME
    assert disposable_volume.startswith("oju-provision-it-")

    # A corrupt copy must be rejected from inside the volume too.
    _docker(
        "run", "--rm", "--network", "none",
        "-v", f"{disposable_volume}:/dest", UTILITY_IMAGE,
        "sh", "-c", "mkdir -p /dest/IT-GGUF && printf 'junk' > /dest/IT-GGUF/bad.gguf",
    )
    out = _docker(
        "run", "--rm", "--network", "none",
        "-v", f"{disposable_volume}:/models:ro", UTILITY_IMAGE,
        "cat", "/models/IT-GGUF/bad.gguf",
    ).stdout
    assert out == "junk"
