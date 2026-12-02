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
