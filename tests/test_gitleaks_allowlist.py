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
import os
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

# Values the tests WRITE INTO PROBE TREES are built here so they never appear as
# literals in this scanned file. Assembling the shapes at runtime is what keeps
# "this test file contains secret-shaped strings" from needing a self-allowlist:
# the allowlist covers the fixtures above (GITHUB_PAT, RSA_PRIVATE_KEY) that
# must be in the source; probe payloads are constructed instead.
PLACEHOLDER_PASSWORD = "pw-" + "secret-" + "12345"
DEBIAN_GPG_FINGERPRINT = "GPG_KEY=" + "7169605F62C751356D054A26A821E680E5FA6305"
# A distinct high-entropy value used to prove a real secret in an allowlisted
# file is still reported (and not the placeholder).
ENTROPY_TOKEN = "Zx81" + "Kq2LmP0aB9cD7eF" + "6gH5jT4r" + "W"

# A native binary is preferred. On hosts without one (the ERE Windows
# workstation), setting GITLEAKS_CONTAINER to a pinned image runs the same
# version through Docker and bind-mounts the probe directory at /probe, so the
# probe still exercises the real gitleaks binary and config.
GITLEAKS_CONTAINER = os.environ.get("GITLEAKS_CONTAINER")

pytestmark = pytest.mark.skipif(
    shutil.which("gitleaks") is None and not GITLEAKS_CONTAINER,
    reason="gitleaks is not installed and GITLEAKS_CONTAINER is not set",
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
    if GITLEAKS_CONTAINER and shutil.which("gitleaks") is None:
        # Bind-mount the probe at /probe and the config read-only, then run the
        # pinned image. --user keeps the JSON report owned by the caller so the
        # temporary directory can be cleaned up on Windows Docker.
        cmd = [
            "docker", "run", "--rm",
            "-v", f"{root}:/probe",
            "-v", f"{CONFIG}:/cfg/.gitleaks.toml:ro",
            GITLEAKS_CONTAINER,
            "dir", "/probe", "--config", "/cfg/.gitleaks.toml",
            "--report-format", "json", "--report-path", "/probe/report.json",
            "--redact", "--no-banner",
        ]
    else:
        cmd = [
            "gitleaks", "dir", str(root), "--config", str(CONFIG),
            "--report-format", "json", "--report-path", str(report),
            "--redact", "--no-banner",
        ]
    subprocess.run(cmd, capture_output=True, text=True, check=False)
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


def test_allowlist_suppresses_the_fixture_but_not_a_real_secret(tmp_path):
    """Scope proof for the *scoped* block (the defect was the unscoped one).

    The same file holds the allowed placeholder and a distinct high-entropy
    token. The placeholder must clear; the token must still be reported. This
    fails if the block becomes a global path allowlist again.
    """
    root = tmp_path / "probe"
    root.mkdir()
    harness = root / "tests"
    harness.mkdir()
    (harness / "test_acceptance_harness.py").write_text(
        f'PW = "{PLACEHOLDER_PASSWORD}"\n'
        f'api_token = "{ENTROPY_TOKEN}"\n',
        encoding="utf-8",
    )
    findings = _scan(root)
    # `--redact` masks Secret/Match, so assert on the rule and the line: line 1
    # is the allowed placeholder, line 2 is the distinct secret.
    secrets = [(f.get("RuleID"), f.get("StartLine")) for f in findings]
    assert not [s for s in secrets if s[1] == 1], (
        f"the placeholder on line 1 was reported; the allowlist stopped matching: {secrets}"
    )
    assert [s for s in secrets if s[1] == 2], (
        "a distinct high-entropy secret on line 2 of the same allowlisted file "
        f"was hidden: {secrets}"
    )


def test_gpg_fingerprint_false_positive_clears_in_trivy_reports(tmp_path):
    """The public Debian GPG fingerprint in a Trivy report is not a credential.

    This is the pre-existing allowlist (2026-11-09/10 reports) carried forward.
    """
    root = tmp_path / "probe"
    report = root / "docs" / "reviews" / "evidence" / "2026-11-09-narration-security"
    report.mkdir(parents=True)
    (report / "trivy_results.json").write_text(
        json.dumps({"created_by": f"ENV {DEBIAN_GPG_FINGERPRINT}"}) + "\n",
        encoding="utf-8",
    )
    findings = _scan(root)
    gpg_hits = [f for f in findings if f.get("StartLine") == 1]
    assert not gpg_hits, f"public GPG fingerprint was reported: {gpg_hits}"


def test_a_new_trivy_report_path_is_still_scanned(tmp_path):
    """The path set is explicit, not a directory wildcard.

    A Trivy report at a path the allowlist does not name must still be scanned,
    so adding a new evidence directory cannot silently disable the GPG exemption.
    """
    root = tmp_path / "probe"
    report = root / "docs" / "reviews" / "evidence" / "2099-01-01-new"
    report.mkdir(parents=True)
    (report / "trivy_new.json").write_text(
        json.dumps({"created_by": f"ENV {DEBIAN_GPG_FINGERPRINT}"}) + "\n",
        encoding="utf-8",
    )
    findings = _scan(root)
    gpg_hits = [f for f in findings if f.get("StartLine") == 1]
    assert gpg_hits, (
        "a Trivy report outside the named paths was skipped; the allowlist has "
        "become a directory wildcard"
    )


def test_every_allowlist_block_is_rule_scoped():
    """Structural guard for the PR #78 defect.

    A block that sets ``paths`` without ``targetRules`` is a global path
    allowlist in gitleaks >= 8.25 and skips the whole file. This reads the
    config as TOML so the rule survives any whitespace/comment change.
    """
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
        pytest.skip("tomllib requires Python 3.11+")
    config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    blocks = config.get("allowlists", [])
    assert blocks, "no allowlists found; the config layout changed"
    offenders = [
        block.get("description", "<unnamed>")
        for block in blocks
        if block.get("paths") and not block.get("targetRules")
    ]
    assert not offenders, (
        "these allowlists match paths without targetRules, so they skip the "
        f"entire file for every rule: {offenders}"
    )


# ---------------------------------------------------------------------------
# Eight-scenario adversarial coverage matrix.
#
# The closure task requires proof that genuine secrets are detected in each of
# the shapes a path allowlist could accidentally suppress. One synthetic tree is
# built and scanned with the pinned binary + the repository config; every
# scenario is asserted independently so a regression names the exact case.
# ---------------------------------------------------------------------------
SCENARIO_PAT = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
SCENARIO_AWS = "AKIA" + "QYLPMN5HHHFPZAM2"
SCENARIO_DIGEST = "sha256:" + "ab" * 32
SCENARIO_PLACEHOLDER = "pw-" + "secret-" + "12345"
SCENARIO_GPG = "GPG_KEY=" + "7169605F62C751356D054A26A821E680E5FA6305"


def _build_scenarios(root: Path) -> None:
    def put(rel: str, text: str) -> None:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    # 1. ordinary source file
    put("app/ordinary.py", f'CLIENT_TOKEN = "{SCENARIO_PAT}"\n')
    # 2. the previously excluded acceptance harness (a named allowlist path)
    put("tests/test_acceptance_harness.py",
        f'PW = "{SCENARIO_PLACEHOLDER}"\nLEAKED = "{SCENARIO_PAT}"\n')
    # 3. deployment evidence file (digest allowlist lives here)
    put("deployments/evidence-20261129/deployment-evidence.json",
        '{"api_image": "%s"}\n{"leaked_token": "%s"}\n'
        % (SCENARIO_DIGEST, SCENARIO_PAT))
    # 4. nested directory
    put("a/b/c/d/nested_secret.py", f'aws_access_key_id = "{SCENARIO_AWS}"\n')
    # 5. filename similar to an allowlisted path
    put("tests/test_acceptance_harness.py.bak", f'LEAKED = "{SCENARIO_PAT}"\n')
    put("docs/reviews/evidence/2026-11-09-narration-security/trivy_results.json.bak",
        '{"leaked_token": "%s"}\n' % SCENARIO_PAT)
    # 6. approved placeholder AND a genuine secret in the same file
    put("docs/reviews/evidence/2026-11-09-narration-security/trivy_results.json",
        '{"created_by": "ENV %s"}\n{"leak": "%s"}\n' % (SCENARIO_GPG, SCENARIO_PAT))
    # 7. image digest AND a genuine secret in one file
    put("deployments/evidence-20261129/mixed.json",
        '{"api_image": "%s"}\n{"leak": "%s"}\n' % (SCENARIO_DIGEST, SCENARIO_PAT))
    # 8. newly introduced tracked file
    put("scripts/new_tool.py", f'GITHUB_TOKEN = "{SCENARIO_PAT}"\n')


def _scan_scenarios(root: Path) -> list[dict]:
    report = root / "report.json"
    if GITLEAKS_CONTAINER and shutil.which("gitleaks") is None:
        subprocess.run(
            ["docker", "run", "--rm", "-v", f"{root}:/probe",
             "-v", f"{CONFIG}:/cfg/.gitleaks.toml:ro", GITLEAKS_CONTAINER,
             "dir", "/probe", "--config", "/cfg/.gitleaks.toml",
             "--report-format", "json", "--report-path", "/probe/report.json",
             "--redact", "--no-banner"],
            check=False,
        )
    else:
        subprocess.run(
            ["gitleaks", "dir", str(root), "--config", str(CONFIG),
             "--report-format", "json", "--report-path", str(report),
             "--redact", "--no-banner"],
            check=False,
        )
    return json.loads(report.read_text(encoding="utf-8")) if report.exists() else []


@pytest.mark.parametrize(
    "relative_path, expected_rule",
    [
        ("app/ordinary.py", "github-pat"),
        ("tests/test_acceptance_harness.py", "github-pat"),
        ("deployments/evidence-20261129/deployment-evidence.json", "github-pat"),
        ("a/b/c/d/nested_secret.py", "aws-access-token"),
        ("tests/test_acceptance_harness.py.bak", "github-pat"),
        ("docs/reviews/evidence/2026-11-09-narration-security/trivy_results.json", "github-pat"),
        ("deployments/evidence-20261129/mixed.json", "github-pat"),
        ("scripts/new_tool.py", "github-pat"),
    ],
)
def test_scenario_secret_is_detected(tmp_path, relative_path, expected_rule):
    """Each of the eight scenarios must produce a blocking finding."""
    root = tmp_path / "probe"
    _build_scenarios(root)
    findings = _scan_scenarios(root)
    hits = [
        f for f in findings
        if (f.get("File") or "").endswith(relative_path)
        and f.get("RuleID") == expected_rule
    ]
    assert hits, (
        f"a genuine secret in {relative_path} was not reported as {expected_rule}; "
        f"findings were: {[(f.get('File'), f.get('RuleID')) for f in findings]}"
    )


def test_scenario_placeholder_and_digest_stay_excluded(tmp_path):
    """The intended exceptions still apply while the secrets beside them fire."""
    root = tmp_path / "probe"
    _build_scenarios(root)
    findings = _scan_scenarios(root)
    harness = [f for f in findings if (f.get("File") or "").endswith(
        "tests/test_acceptance_harness.py")]
    assert not [f for f in harness if f.get("StartLine") == 1], (
        "the intentional placeholder password was reported; the narrow value "
        f"exception stopped matching: {harness}"
    )
    digest_file = [f for f in findings if (f.get("File") or "").endswith(
        "deployments/evidence-20261129/mixed.json")]
    assert not [f for f in digest_file if f.get("StartLine") == 1], (
        "the bare image digest was reported as a secret"
    )
    assert [f for f in digest_file if f.get("StartLine") == 2], (
        "the genuine secret beside the digest was suppressed"
    )


def test_scenario_scan_exits_nonzero_when_secrets_are_present(tmp_path):
    """The scanner's own exit status must block CI, not just the report content."""
    root = tmp_path / "probe"
    _build_scenarios(root)
    report = root / "report.json"
    if GITLEAKS_CONTAINER and shutil.which("gitleaks") is None:
        result = subprocess.run(
            ["docker", "run", "--rm", "-v", f"{root}:/probe",
             "-v", f"{CONFIG}:/cfg/.gitleaks.toml:ro", GITLEAKS_CONTAINER,
             "dir", "/probe", "--config", "/cfg/.gitleaks.toml", "--no-banner"],
            check=False, capture_output=True, text=True,
        )
    else:
        result = subprocess.run(
            ["gitleaks", "dir", str(root), "--config", str(CONFIG),
             "--report-path", str(report), "--no-banner"],
            check=False, capture_output=True, text=True,
        )
    assert result.returncode != 0, (
        "gitleaks exited zero with synthetic secrets present, so the CI step "
        f"would not fail: {result.stdout} {result.stderr}"
    )
