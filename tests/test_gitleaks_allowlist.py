"""Gitleaks allowlist precision.

These tests run the real gitleaks binary against a synthetic tree that mirrors
the allowlisted paths. They pin the property PR #78 claims:

* the intended false positives (bare image digests, the harness placeholder
  password) clear;
* genuinely secret-looking values placed in the SAME files are still reported.

The second property is the one that regressed: a top-level ``[[allowlists]]``
block matching only on ``paths`` is a global path allowlist in gitleaks >= 8.25,
so the whole file is skipped and a real token in it is invisible. The fix sets
``targetRules`` on every block.

Skipped when gitleaks is not on PATH, so the unit suite runs anywhere. CI
installs the pinned binary (see ci-security.yml).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".gitleaks.toml"

GITHUB_PAT = "ghp_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
RSA_PRIVATE_KEY = (
    "-----BEGIN RSA PRIVATE KEY-----\n"
    "MIIBOgIBAAJBAKj34GkxFhD90vcNLYLInFEX6Ppy1tPf9Cnzj4p4WGeKLs1Pt8Qu\n"
    "KUpRKfFLfRYC9AIKjbJTWit+CqvjWYzvQwECAwEAAQJAIJLixBy2qpFoS4DSmoEm\n"
    "-----END RSA PRIVATE KEY-----\n"
)

pytestmark = pytest.mark.skipif(
    shutil.which("gitleaks") is None,
    reason="gitleaks is not installed in this environment",
)


def _build_probe(root: Path) -> None:
    evidence = root / "deployments" / "evidence-20261129"
    evidence.mkdir(parents=True)
    # Image digests in the shape the deployment evidence uses, under key-like
    # names. The generic-api-key rule must not fire on these.
    (evidence / "deployment-evidence.json").write_text(
        json.dumps({
            "api_image": "sha256:" + "8e" * 32,
            "api_container_after": "sha256:" + "8e" * 32,
            "worker_image": "sha256:" + "5b" * 32,
        }),
        encoding="utf-8",
    )
    harness = root / "tests"
    harness.mkdir()
    # The placeholder password (must clear) plus a real PAT and key (must fire).
    (harness / "test_acceptance_harness.py").write_text(
        'PW = "pw-secret-12345"\n'
        'def set_weak_password(p):\n'
        '    return {"password": PW}\n'
        f'LEAKED_TOKEN = "{GITHUB_PAT}"\n'
        f'KEY = """{RSA_PRIVATE_KEY}"""\n',
        encoding="utf-8",
    )


def _scan(root: Path) -> list[dict]:
    report = root / "report.json"
    subprocess.run(
        ["gitleaks", "dir", str(root), "--config", str(CONFIG),
         "--report-format", "json", "--report-path", str(report),
         "--redact", "--no-banner"],
        capture_output=True, text=True, check=False,
    )
    if not report.exists():
        return []
    return json.loads(report.read_text(encoding="utf-8"))


def test_digests_are_not_flagged(tmp_path):
    root = tmp_path / "probe"
    _build_probe(root)
    findings = _scan(root)
    digest_hits = [
        f for f in findings
        if (f.get("File") or "").endswith("deployment-evidence.json")
    ]
    assert not digest_hits, f"image digests were flagged as secrets: {digest_hits}"


def test_placeholder_password_is_not_flagged(tmp_path):
    root = tmp_path / "probe"
    _build_probe(root)
    findings = _scan(root)
    pw_hits = [f for f in findings if "pw-secret-12345" in (f.get("Secret") or "")]
    assert not pw_hits, f"the placeholder password was reported: {pw_hits}"


def test_real_secrets_in_allowlisted_file_are_still_detected(tmp_path):
    """The regression: the harness file must not be skipped wholesale."""
    root = tmp_path / "probe"
    _build_probe(root)
    findings = _scan(root)
    in_harness = [
        f for f in findings
        if (f.get("File") or "").endswith("tests/test_acceptance_harness.py")
    ]
    assert in_harness, (
        "no finding in the harness file at all - the allowlist is a global path "
        "allowlist that skips the whole file, hiding real secrets in it"
    )
    rules = {f.get("RuleID") for f in in_harness}
    assert "github-pat" in rules, rules
    assert "private-key" in rules, rules
