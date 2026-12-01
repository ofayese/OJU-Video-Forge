"""The workflow's identity step must emit real layer evidence.

Regression for the defect that made PR #78's first run fail: the step read
``ImageConfig.RootFS.Layers``, but Trivy writes ``ImageConfig.rootfs.diff_ids``.
The step therefore persisted an empty array, and the gate correctly refused it
as "layers file is empty" - three CI steps after the actual mistake.

This parses the workflow itself, so the test fails if the step's key names drift
away from what the scanner actually emits.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci-security.yml"


def _identity_script() -> str:
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = wf["jobs"]["secrets-sbom-containers"]["steps"]
    step = next(
        s for s in steps
        if str(s.get("name", "")).startswith("Verify narration image identity")
    )
    return step["run"].split("<<'PY'", 1)[1].rsplit("PY", 1)[0]


def _trivy_report(layers: list[str], revision: str) -> dict:
    """The shape Trivy 0.76 actually emits for --input."""
    return {
        "SchemaVersion": 2,
        "Metadata": {
            "ImageID": "sha256:" + "ab" * 32,
            "ImageConfig": {
                "config": {"Labels": {
                    "org.opencontainers.image.revision": revision}},
                "rootfs": {"type": "layers", "diff_ids": layers},
            },
        },
        "Results": [],
    }


def _run_step(report: dict, expected_revision: str) -> tuple[int, Path, str]:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp / "ovf-narration.trivy.json").write_text(
            json.dumps(report), encoding="utf-8")
        env = dict(os.environ, RUNNER_TEMP=td,
                   EXPECTED_REVISION=expected_revision)
        proc = subprocess.run([sys.executable, "-c", _identity_script()],
                              env=env, capture_output=True, text=True)
        out = tmp / "narration-layers.json"
        payload = json.loads(out.read_text()) if out.exists() else None
        # Copy out before the temp dir is removed.
        return proc.returncode, payload, proc.stderr


LAYERS = ["sha256:" + c * 64 for c in "abcdef"]
REV = "584672ba0acee4a90ceb74681bc44d3dbe1e4d68"


def test_layers_are_read_from_rootfs_diff_ids():
    code, payload, err = _run_step(_trivy_report(LAYERS, REV), REV)
    assert code == 0, err
    assert payload == LAYERS


def test_revision_mismatch_fails_closed():
    code, payload, err = _run_step(_trivy_report(LAYERS, REV), "0" * 40)
    assert code == 1
    assert "does not carry the expected OCI revision" in err


def test_empty_layer_set_fails_closed():
    """An empty evidence file must never be produced."""
    code, payload, err = _run_step(_trivy_report([], REV), REV)
    assert code == 1
    assert "no layer digests" in err


def test_missing_image_config_fails_closed():
    report = {"Metadata": {"ImageID": "sha256:" + "ab" * 32}}
    code, payload, err = _run_step(report, REV)
    assert code == 1


@pytest.mark.parametrize("count", [1, 14, 30])
def test_layer_count_is_preserved(count):
    layers = [f"sha256:{i:04x}" + "0" * 60 for i in range(count)]
    code, payload, err = _run_step(_trivy_report(layers, REV), REV)
    assert code == 0, err
    assert len(payload) == count
