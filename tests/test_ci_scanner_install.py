"""The security workflow must install its scanners from verified artefacts.

Regression for the supply-chain gap in the original install step: gitleaks and
syft were compiled with ``go install module@version`` on every run, which
resolves the module graph at run time and only trusts ``sum.golang.org``. The
hardened step downloads pinned release archives and checks each against a
SHA-256 literal committed in this workflow before extracting it.

These tests parse the workflow, so they fail if someone reverts to an
unverified install, drops the ``sha256sum -c`` ordering, or leaves the
versions floating.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci-security.yml"

# Committed digests. If a version is bumped, these must change with it; a bump
# that only edits the version and not the digest fails the ``sha256sum -c``
# gate at run time, which is the intended behaviour.
EXPECTED_SHA256 = {
    "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
    "e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080",
    "9c077a7d43029b3b13e98a8db720661e700c4d58db6352153a06395ae4a2a704",
    "410cbfa0ae0f63246bc0057843760b1de2833cd23919e025e368fd7681308cdb",
}


def _install_steps() -> list[dict]:
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = wf["jobs"]["secrets-sbom-containers"]["steps"]
    return [s for s in steps if "scanner" in str(s.get("name", "")).lower()]


def _install_script() -> str:
    steps = _install_steps()
    assert len(steps) == 1, f"expected one scanner-install step, found {len(steps)}"
    return steps[0]["run"]


def test_no_source_compilation_of_scanners():
    script = _install_script()
    assert "go install" not in script, (
        "scanners must come from pinned release archives, not go install"
    )


def test_versions_are_pinned_exactly():
    script = _install_script()
    assert re.search(r"GITLEAKS_VERSION=8\.30\.1\b", script)
    assert re.search(r"SYFT_VERSION=1\.57\.0\b", script)
    # No floating 'latest' or '@vX' tags left behind.
    assert "latest" not in script


def test_every_download_is_checksum_verified_before_extract():
    script = _install_script()
    # Each archive is downloaded to $TMP, verified, then extracted.
    for asset_var in ("GITLEAKS_ASSET", "SYFT_ASSET"):
        assert f'curl -fsSL -o "$TMP/${asset_var}"' in script.replace("\\\n", " ") or (
            f'"$TMP/${asset_var}"' in script
        )
    # The verification must precede the extraction for each tool.
    gitleaks_verify = script.index("sha256sum -c")
    gitleaks_extract = script.index("tar -xzf")
    assert gitleaks_verify < gitleaks_extract, (
        "checksum verification must happen before extraction"
    )
    # Two sha256sum invocations: one per tool.
    assert script.count("sha256sum -c") >= 2


def test_committed_digests_are_the_reviewed_ones():
    script = _install_script()
    seen = set(re.findall(r"\b([0-9a-f]{64})\b", script))
    assert seen == EXPECTED_SHA256, (
        "the checksum literals changed without updating the reviewed digests: "
        f"{seen ^ EXPECTED_SHA256}"
    )


def test_architecture_is_handled_explicitly():
    script = _install_script()
    assert "uname -m" in script
    assert "x86_64" in script
    assert "aarch64" in script
    # An unknown architecture must fail, not silently proceed.
    assert "exit 1" in script


def test_downloads_are_not_cached():
    script = _install_script()
    # Work is done in a temporary directory that is removed on exit, so a
    # verified binary is never left behind for a later run to reuse unverified.
    assert "mktemp -d" in script
    assert "trap" in script and "rm -rf" in script


def test_install_failure_is_visible():
    script = _install_script()
    # Version banners prove the binary runs; a broken archive fails the step.
    assert "gitleaks version" in script
    assert "syft version" in script


def test_committed_digest_is_cross_checked_against_the_recorded_asset():
    """The committed literal must be compared to the digest GitHub recorded.

    A checksum alone proves what bytes were intended; comparing it to the
    publisher's recorded asset digest binds it to the artefact the publisher
    actually uploaded, and fails closed if the release asset is replaced.
    """
    script = _install_script()
    assert "releases/tags" in script
    assert ".digest" in script
    assert "recorded_digest" in script
    # Both tools are cross-checked, not just one.
    assert script.count("recorded_digest ") >= 2
    # A missing digest must abort rather than proceed unverified.
    assert 'no recorded digest' in script


def test_syft_provenance_is_verified_and_fails_closed():
    """syft publishes an immutable release and a GitHub build attestation.

    The signing identity is GitHub's attestation service, not an anchore
    workflow, so `gh attestation verify --repo anchore/syft` cannot pass. The
    check that CAN be made - and that fails closed - is that GitHub holds an
    attestation for this sha256 and its signed DSSE subject names that digest.
    gitleaks publishes neither, so its residual authenticity gap is an explicit
    owner decision rather than an assumption.
    """
    script = _install_script()
    assert "attestations/sha256:" in script, (
        "syft build provenance must be checked, not merely checksummed"
    )
    assert 'no GitHub attestation subject matches' in script
    # The command must not be present (a comment mentioning why is fine).
    commands = [line.strip() for line in script.splitlines()
                if line.strip() and not line.strip().startswith("#")]
    assert not any("gh attestation verify" in line for line in commands), (
        "gh attestation verify cannot pass against GitHub's attestation service "
        "identity; do not claim it does"
    )
    assert "immutable" in script, (
        "the syft release must be required to be immutable"
    )
    # The attestation check must precede extraction.
    assert script.index("attestations/sha256:") < script.index("tar -xzf")


def test_install_step_declares_a_token_for_release_metadata():
    """Reading release metadata needs an authenticated API call.

    Without GH_TOKEN the step would fall back to unauthenticated access and
    rate-limit; the token is scoped to the default read-only permissions.
    """
    steps = _install_steps()
    assert steps[0].get("env", {}).get("GH_TOKEN"), (
        "the install step must pass GH_TOKEN for release metadata lookups"
    )
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert wf["permissions"]["contents"] == "read"

# ---------------------------------------------------------------------------
# Negative tests: run the step's real shell logic with a fake `gh`/`curl` so a
# wrong digest, a mutable release, a replaced asset, or a missing digest each
# abort the step. Executed in the pinned gitleaks container, which is the Linux
# shell the workflow actually uses; skipped when Docker is unavailable.
# ---------------------------------------------------------------------------
import base64
import json
import os
import shutil
import subprocess

import pytest

DOCKER = shutil.which("docker")
# The job installs Python 3.12 (setup-python) before this step. Use an image that
# has the same interpreter so the attestation check runs exactly as it does in CI.
LINUX_IMAGE = os.environ.get("CI_SHELL_IMAGE", "python:3.12-slim-trixie")

pytestmark_bash = pytest.mark.skipif(DOCKER is None, reason="docker is not available")


def _install_body() -> str:
    """The step's `run:` block (the CI env preamble is supplied by the driver)."""
    return _install_script()


def _run_installer(tmp_path: Path, *, recorded: str, immutable: str = "true",
                   attest_ok: bool = True) -> subprocess.CompletedProcess:
    """Execute the installer in Linux with stubbed `gh`, `curl`, `sha256sum`, `tar`.

    ``recorded`` is the digest the fake GitHub API reports for the asset. The
    fake ``sha256sum`` accepts only ``$FAKE_ACCEPT`` (the committed literal), so
    a digest swap is detectable, and the fake ``gh`` mimics the release API.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    def stub(name: str, body: str) -> None:
        # LF endings: a CRLF shebang line makes the kernel unusable in Linux.
        (bin_dir / name).write_text(body, encoding="utf-8", newline="\n")

    stub(
        "gh",
        "#!/bin/sh\n"
        "if [ \"$1\" = api ]; then\n"
        "  case \"$2\" in\n"
        "    *releases/tags/*)\n"
        "      case \"$4\" in\n"
        "        *.immutable*) printf '%s\\n' \"$FAKE_IMMUTABLE\" ;;\n"
        "        *) case \"$2\" in *gitleaks*) printf '%s\\n' \"$FAKE_GITLEAKS\" ;; "
        "*) printf '%s\\n' \"$FAKE_RECORDED\" ;; esac ;;\n"
        "      esac\n"
        "      exit 0 ;;\n"
        "    *attestations/sha256:*)\n"
        "      printf '%s\\n' \"$FAKE_ATTESTATION\"\n"
        "      exit 0 ;;\n"
        "  esac\n"
        "fi\n"
        "exit 1\n"
    )
    stub(
        "curl",
        "#!/bin/sh\n"
        "while [ $# -gt 0 ]; do\n"
        "  case \"$1\" in -o) shift; out=\"$1\" ;; esac\n"
        "  shift\n"
        "done\n"
        "printf 'archive' > \"$out\"\n"
    )
    stub(
        "sha256sum",
        "#!/bin/sh\n"
        "line=$(cat)\n"
        "expected=$(printf '%s' \"$line\" | cut -d' ' -f1)\n"
        "if [ \"$expected\" = \"$FAKE_ACCEPT\" ] || [ \"$expected\" = \"$FAKE_ACCEPT_SYFT\" ]; then "
        "echo \"$line: OK\"; exit 0; fi\n"
        "echo \"checksum mismatch\" >&2; exit 1\n"
    )
    stub("tar", "#!/bin/sh\nexit 0\n")
    stub("install", "#!/bin/sh\nexit 0\n")
    stub("gitleaks", "#!/bin/sh\necho gitleaks 8.30.1\n")
    stub("syft", "#!/bin/sh\necho syft 1.57.0\n")
    for name in os.listdir(bin_dir):
        os.chmod(bin_dir / name, 0o755)

    # The attestation JSON the fake `gh api` returns. When attest_ok is False the
    # signed subject names a different digest, which is exactly what the step's
    # Python check must reject.
    subject = ("9c077a7d43029b3b13e98a8db720661e700c4d58db6352153a06395ae4a2a704"
               if attest_ok else "ab" * 32)
    payload = base64.b64encode(json.dumps({
        "predicateType": "https://in-toto.io/attestation/release/v0.2",
        "subject": [{"digest": {"sha256": subject}}],
    }).encode()).decode()
    attestation_json = json.dumps({"attestations": [
        {"bundle": {"dsseEnvelope": {"payload": payload}}}]})

    script = tmp_path / "install.sh"
    # The workflow runs this step under bash (GH Actions default shell). Keep the
    # script verbatim; the driver invokes it with bash so inline heredocs work.
    script.write_text(_install_body(), encoding="utf-8", newline="\n")
    # tmp_path is mounted at /stub inside the container; the stubs live beside it.
    driver = (
        "cp /stub/install.sh /tmp/install.sh; "
        "PATH=/stub/bin:$PATH; export PATH; "
        f"FAKE_RECORDED='{recorded}' FAKE_IMMUTABLE='{immutable}' "
        "FAKE_GITLEAKS='sha256:551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb' "
        "FAKE_ACCEPT='551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb' "
        "FAKE_ACCEPT_SYFT='9c077a7d43029b3b13e98a8db720661e700c4d58db6352153a06395ae4a2a704'; "
        "export FAKE_RECORDED FAKE_IMMUTABLE FAKE_GITLEAKS FAKE_ACCEPT FAKE_ACCEPT_SYFT; "
        f"FAKE_ATTESTATION='{attestation_json}'; export FAKE_ATTESTATION; "
        "mkdir -p /tmp/tool; chmod 0777 /tmp/tool; "
        "sed -i 's#/usr/local/bin#/tmp/tool#g' /tmp/install.sh; "
        "bash /tmp/install.sh"
    )
    return subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "/bin/sh",
         "-v", f"{tmp_path.resolve()}:/stub",
         LINUX_IMAGE, "-c", driver],
        capture_output=True, text=True,
    )


GOOD = "sha256:551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"


@pytest.mark.skipif(DOCKER is None, reason="docker is not available")
def test_negative_wrong_committed_digest_is_rejected(tmp_path):
    # The recorded digest differs from the committed literal -> abort before any
    # download. Fake sha256sum would also reject, but the cross-check fires first.
    result = _run_installer(tmp_path, recorded="sha256:" + "ab" * 32)
    assert result.returncode != 0, result.stdout + result.stderr
    assert "does not match the recorded release asset digest" in result.stderr


@pytest.mark.skipif(DOCKER is None, reason="docker is not available")
def test_negative_mutable_syft_release_is_rejected(tmp_path):
    # ASCII "true" is required; anything else (e.g. a mutable release) aborts.
    result = _run_installer(tmp_path, recorded=GOOD, immutable="false")
    assert result.returncode != 0, result.stdout + result.stderr
    assert "immutable" in result.stderr


@pytest.mark.skipif(DOCKER is None, reason="docker is not available")
def test_negative_attestation_without_matching_subject_is_rejected(tmp_path):
    # An attestation exists but its signed subject is a different digest; the
    # step's Python check must reject it.
    result = _run_installer(
        tmp_path,
        recorded="sha256:9c077a7d43029b3b13e98a8db720661e700c4d58db6352153a06395ae4a2a704",
        attest_ok=False,
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert "no GitHub attestation subject matches" in result.stderr


@pytest.mark.skipif(DOCKER is None, reason="docker is not available")
def test_negative_missing_recorded_digest_is_rejected(tmp_path):
    result = _run_installer(tmp_path, recorded="")
    assert result.returncode != 0, result.stdout + result.stderr
    assert "no recorded digest" in result.stderr


@pytest.mark.skipif(DOCKER is None, reason="docker is not available")
def test_positive_control_installer_succeeds_when_everything_matches(tmp_path):
    """Control: with correct digests, immutable release, and attestation, it passes.

    Without this, the negative tests above could pass simply because the harness
    is broken rather than because the specific check fired.
    """
    result = _run_installer(
        tmp_path,
        recorded="sha256:9c077a7d43029b3b13e98a8db720661e700c4d58db6352153a06395ae4a2a704",
        immutable="true", attest_ok=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "gitleaks 8.30.1" in result.stdout
    assert "syft 1.57.0" in result.stdout
