from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts import validate_acceptance_register, validate_repository

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("bash") is None, reason="Bash is required to exercise the lifecycle helper")
@pytest.mark.skipif(os.name == "nt", reason="bash not available on Windows")
@pytest.mark.parametrize(("environment", "narration", "project", "expect_narration"), [
    ("application", False, "oju-video-forge", False),
    ("application", True, "oju-video-forge", True),
    # The narration overlay is supported for acceptance as well as application
    # (scripts/forge.sh); acceptance simply requires its own private env file.
    ("acceptance", True, "oju-video-forge-acceptance", True),
@pytest.mark.parametrize(("environment", "narration", "expected"), [
    ("application", False, 0),
    ("application", True, 0),
    ("acceptance", True, 0),
    ("integration", True, 1),
])
def test_forge_bash_selects_narration_overlay(tmp_path, environment, narration, expected):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / "forge.sh", scripts / "forge.sh")
    # Synthetic, non-production secrets. Distinct per environment: forge.sh
    # rejects two environments that share one database secret.
    (tmp_path / ".env").write_text(f"DB_PASSWORD={'a' * 40}\n", encoding="utf-8")
    (tmp_path / ".env.acceptance.local").write_text(f"DB_PASSWORD={'b' * 40}\n", encoding="utf-8")
    (tmp_path / ".env").write_text(f"DB_PASSWORD={'x' * 40}\n", encoding="utf-8")
    (tmp_path / ".env.acceptance.local").write_text(f"DB_PASSWORD={'y' * 40}\n", encoding="utf-8")
    (tmp_path / ".env.integration.local").write_text(f"DB_PASSWORD={'z' * 40}\n", encoding="utf-8")
    docker = tmp_path / "docker"
    docker.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    docker.chmod(0o755)
    env = os.environ.copy()
    for key in ("COMPOSE_PROJECT_NAME", "COMPOSE_FILE", "COMPOSE_PROFILES", "DB_PASSWORD"):
        env.pop(key, None)
    env["PATH"] = f"{tmp_path}{os.pathsep}{env['PATH']}"
    args = ["bash", str(scripts / "forge.sh"), environment]
    if narration:
        args.append("--narration")
    result = subprocess.run([*args, "config", "--quiet"], env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    assert result.returncode == expected, result.stderr
    if expected == 0:
        assert ("compose.narration.yaml" in result.stdout) is narration
        project = "oju-video-forge" if environment == "application" else f"oju-video-forge-{environment}"
        assert result.stdout.splitlines()[1:3] == ["--project-name", project]
    else:
        assert "The narration overlay is supported only for application and acceptance." in result.stderr


@pytest.mark.skipif(shutil.which("bash") is None, reason="Bash is required to exercise the lifecycle helper")
@pytest.mark.skipif(os.name == "nt", reason="bash not available on Windows")
def test_forge_bash_rejects_missing_private_env(tmp_path):
    """A test environment without its own private env file fails closed.

    This is the testable environment contract: no live production secret is
    required, and the production requirement (a per-environment private file
    with a strong, unique secret) is never relaxed.
    """
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / "forge.sh", scripts / "forge.sh")
    (tmp_path / ".env").write_text(f"DB_PASSWORD={'a' * 40}\n", encoding="utf-8")
    docker = tmp_path / "docker"
    docker.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    docker.chmod(0o755)
    env = os.environ.copy()
    for key in ("COMPOSE_PROJECT_NAME", "COMPOSE_FILE", "COMPOSE_PROFILES", "DB_PASSWORD"):
        env.pop(key, None)
    env["PATH"] = f"{tmp_path}{os.pathsep}{env['PATH']}"
    result = subprocess.run(["bash", str(scripts / "forge.sh"), "acceptance", "--narration",
                             "config", "--quiet"], env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    assert result.returncode == 1
    assert "Private environment file is missing." in result.stderr
    assert result.returncode == expected
    if expected == 0:
        assert ("compose.narration.yaml" in result.stdout) is narration
        project = "oju-video-forge" if environment == "application" else f"oju-video-forge-{environment}"
        assert result.stdout.splitlines()[1:3] == ["--project-name", project]
    else:
        assert "The narration overlay is supported only for application and acceptance." in result.stderr


def test_customization_validation_rejects_list_apply_to(tmp_path, monkeypatch):
    github = tmp_path / ".github"
    instructions = github / "instructions"
    instructions.mkdir(parents=True)
    (github / "agents").mkdir()
    (instructions / "example.instructions.md").write_text(
        '---\nname: Example\ndescription: Example instruction\napplyTo:\n  - "**/*.py"\n---\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(validate_repository, "GITHUB", github)

    with pytest.raises(ValueError, match="applyTo must scope the instruction"):
        validate_repository.validate_customizations()


def test_customization_validation_accepts_repository_frontmatter(tmp_path, monkeypatch):
    github = tmp_path / ".github"
    shutil.copytree(ROOT / ".github" / "instructions", github / "instructions")
    (github / "agents").mkdir()
    monkeypatch.setattr(validate_repository, "GITHUB", github)

    validate_repository.validate_customizations()


@pytest.mark.parametrize(
    "register",
    [
        {"current_gates": None},
        {"current_gates": [{"gate_id": ["invalid"], "status": "NOT_RUN"}]},
    ],
)
def test_acceptance_validation_returns_schema_errors_for_invalid_gate_types(tmp_path, register):
    path = tmp_path / "register.yaml"
    path.write_text(yaml.safe_dump(register), encoding="utf-8")

    assert validate_acceptance_register.validate(path)


def test_acceptance_validation_accepts_relative_register_path(monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(
        sys,
        "argv",
        ["validate_acceptance_register.py", "--register", "docs/reviews/ERE-ACCEPTANCE-REGISTER.yaml"],
    )

    assert validate_acceptance_register.main() == 0
    output = capsys.readouterr().out
    expected = "PASS: docs/reviews/ERE-ACCEPTANCE-REGISTER.yaml matches"
    if os.name == "nt":
        expected = expected.replace("/", "\\")
    assert expected in output


def test_action_pin_validation_matches_nested_list_actions(tmp_path, monkeypatch):
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    sha = "a" * 40
    workflow = workflows / "ci.yml"
    workflow.write_text(
        f"steps:\n  - uses: github/codeql-action/init@{sha}\n", encoding="utf-8"
    )
    monkeypatch.setattr(validate_repository, "GITHUB", tmp_path)

    validate_repository.validate_action_pins()

    workflow.write_text(
        "steps:\n  - uses: github/codeql-action/init@main\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="not pinned to a commit SHA"):
        validate_repository.validate_action_pins()
