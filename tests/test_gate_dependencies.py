"""The gate's exit codes must distinguish a dependency failure from a verdict.

Exit 2 means "PyYAML is required" - a broken environment, not a security
decision. CI logs it identically to a real gate failure, which is how a missing
dependency could be mistaken for a blocked build (or, worse, a blocked build for
a broken environment). These tests pin the contract that the CI job installs the
dependency and that exit 2 stays reserved for the missing-dependency case.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci-security.yml"
GATE = ROOT / "scripts" / "validate_security_exceptions.py"
LOCK = ROOT / "requirements-gate.lock.txt"


def _job_steps() -> list[dict]:
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return wf["jobs"]["secrets-sbom-containers"]["steps"]


def test_gate_job_installs_its_python_dependency():
    """The job that runs the gate must install PyYAML, with hashes."""
    runs = [s.get("run", "") for s in _job_steps()]
    assert any("requirements-gate.lock.txt" in r and "--require-hashes" in r
               for r in runs), (
        "the gate imports PyYAML; the job must install it with --require-hashes"
    )


def test_gate_lock_pins_pyyaml_with_hashes():
    text = LOCK.read_text(encoding="utf-8")
    assert "pyyaml==" in text.lower()
    assert "--hash=sha256:" in text
    # Every pin must carry a hash, or --require-hashes rejects the install.
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "==" in s and not s.startswith("--"):
            assert "--hash=sha256:" in text, f"{s} has no hash"


def test_gate_exits_2_only_when_yaml_is_unavailable(tmp_path):
    """Exit 2 is the missing-dependency sentinel, never a security verdict."""
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps({"Metadata": {"ImageID": "sha256:" + "ab" * 32},
                                "Results": []}), encoding="utf-8")
    manifest = tmp_path / "e.yaml"
    manifest.write_text("proposed: {}\n", encoding="utf-8")

    # Simulate an interpreter without PyYAML by shadowing the import.
    blocker = tmp_path / "sitecustomize.py"
    blocker.write_text(
        "import builtins\n"
        "_real = builtins.__import__\n"
        "def _fake(name, *a, **k):\n"
        "    if name == 'yaml':\n"
        "        raise ImportError('simulated: no PyYAML')\n"
        "    return _real(name, *a, **k)\n"
        "builtins.__import__ = _fake\n",
        encoding="utf-8")

    env = {"PYTHONPATH": str(tmp_path), "PATH": ""}
    proc = subprocess.run(
        [sys.executable, str(GATE), "--trivy", str(scan),
         "--exceptions", str(manifest), "--image", "sha256:" + "ab" * 32],
        capture_output=True, text=True, env=env)
    assert proc.returncode == 2, (proc.returncode, proc.stderr)
    assert "PyYAML is required" in proc.stderr


def test_gate_does_not_exit_2_in_a_normal_environment(tmp_path):
    """With the dependency present, a clean scan exits 0 - never 2."""
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps({"Metadata": {"ImageID": "sha256:" + "ab" * 32},
                                "Results": []}), encoding="utf-8")
    manifest = tmp_path / "e.yaml"
    manifest.write_text("proposed: {}\n", encoding="utf-8")
    layers = tmp_path / "layers.json"
    layers.write_text(json.dumps(["sha256:" + "cd" * 32]), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(GATE), "--trivy", str(scan),
         "--exceptions", str(manifest), "--image", "sha256:" + "ab" * 32,
         "--layers", str(layers)],
        capture_output=True, text=True)
    assert proc.returncode == 0, (proc.returncode, proc.stderr)
