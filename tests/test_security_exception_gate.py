"""Regression tests for the exception-aware HIGH/CRITICAL gate.

Every case here encodes a fail-closed property: the gate must block unless an
owner-approved, unexpired, image- and revision-bound exception exactly covers
the scanned inventory. A gate that can be made to pass without all of those is
a broken gate.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "scripts" / "validate_security_exceptions.py"

IMAGE = "sha256:" + "ab" * 32
REVISION = "584672ba0acee4a90ceb74681bc44d3dbe1e4d68"
NOW = "2026-12-01T12:00:00+00:00"


def _scan(*findings: dict) -> dict:
    return {
        "Metadata": {
            "ImageID": IMAGE,
            "ImageConfig": {"config": {"Labels": {
                "org.opencontainers.image.revision": REVISION}}},
        },
        "Results": [{"Class": "os-pkgs", "Vulnerabilities": list(findings)}],
    }


def _vuln(cve="CVE-2026-0001", pkg="libexpat1", inst="2.9.0-1", fixed=None,
          sev="HIGH") -> dict:
    return {
        "VulnerabilityID": cve,
        "PkgName": pkg,
        "InstalledVersion": inst,
        "FixedVersion": fixed or "",
        "Severity": sev,
    }


def _active(**over) -> dict:
    body = {
        "status": "approved",
        "owner_approval_ref": "SECEX-2026-001",
        "image": IMAGE,
        "oci_revision": REVISION,
        "expires": "2026-12-31T23:59:59Z",
        "findings": [{"cve": "CVE-2026-0001", "component": "libexpat1",
                      "installed": "2.9.0-1"}],
    }
    body.update(over)
    return body


def _write(tmp_path: Path, scan: dict, manifest: dict) -> tuple[Path, Path]:
    s = tmp_path / "scan.json"
    s.write_text(json.dumps(scan), encoding="utf-8")
    m = tmp_path / "exceptions.yaml"
    m.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return s, m


def _run(scan: Path, manifest: Path, image: str = IMAGE) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GATE), "--trivy", str(scan),
         "--exceptions", str(manifest), "--image", image, "--now", NOW],
        capture_output=True, text=True,
    )


def test_no_exception_blocks_every_finding(tmp_path):
    scan, manifest = _write(tmp_path, _scan(_vuln()), {"proposed": _active()})
    r = _run(scan, manifest)
    assert r.returncode == 1
    assert "no active exception" in r.stderr


def test_proposed_block_cannot_authorise(tmp_path):
    """A `proposed:` block must never be honoured.

    The original validator did `data.get("proposed") or data.get("active")`,
    so an unapproved `proposed:` block shadowed an approved `active:` one.
    """
    _, m_active = _write(tmp_path, _scan(_vuln()), {"active": _active()})
    assert _run(tmp_path / "scan.json", m_active).returncode == 0
    scan, manifest = _write(
        tmp_path, _scan(_vuln()), {"proposed": _active(), "active": _active()})
    r = _run(scan, manifest)
    assert r.returncode == 0
    assert "ignoring 'proposed'" in r.stderr


def test_approved_exact_match_passes(tmp_path):
    scan, manifest = _write(tmp_path, _scan(_vuln()), {"active": _active()})
    r = _run(scan, manifest)
    assert r.returncode == 0, r.stderr


def test_expired_exception_blocks(tmp_path):
    scan, manifest = _write(
        tmp_path, _scan(_vuln()),
        {"active": _active(expires="2026-11-30T23:59:59Z")})
    r = _run(scan, manifest)
    assert r.returncode == 1
    assert "expired" in r.stderr


def test_wrong_image_digest_blocks(tmp_path):
    scan, manifest = _write(tmp_path, _scan(_vuln()), {"active": _active()})
    r = _run(scan, manifest, image="sha256:" + "cd" * 32)
    assert r.returncode == 1


def test_oci_revision_mismatch_blocks(tmp_path):
    """Same digest, different source revision must not inherit the exception."""
    scan, manifest = _write(
        tmp_path, _scan(_vuln()),
        {"active": _active(oci_revision="0" * 40)})
    r = _run(scan, manifest)
    assert r.returncode == 1
    assert "oci_revision" in r.stderr


@pytest.mark.parametrize("severity", ["HIGH", "CRITICAL"])
def test_new_blocking_finding_blocks(tmp_path, severity):
    scan, manifest = _write(
        tmp_path,
        _scan(_vuln(), _vuln(cve="CVE-2099-9999", pkg="newpkg", sev=severity)),
        {"active": _active()})
    r = _run(scan, manifest)
    assert r.returncode == 1
    assert "UNCOVERED" in r.stderr


def test_newly_available_fix_blocks(tmp_path):
    """A fix appearing for an exempted CVE voids the exception for it."""
    scan, manifest = _write(
        tmp_path, _scan(_vuln(fixed="2.10.0-1")), {"active": _active()})
    r = _run(scan, manifest)
    assert r.returncode == 1
    assert "FIX-AVAILABLE" in r.stderr


def test_altered_installed_version_blocks(tmp_path):
    scan, manifest = _write(
        tmp_path, _scan(_vuln(inst="2.9.0-1")),
        {"active": _active(findings=[{
            "cve": "CVE-2026-0001", "component": "libexpat1",
            "installed": "9.9.9"}])})
    r = _run(scan, manifest)
    assert r.returncode == 1
    assert "VERSION-CHANGED" in r.stderr


@pytest.mark.parametrize("over", [
    {"status": "revoked"},
    {"status": "proposed"},
    {"owner_approval_ref": None},
    {"owner_approval_ref": "   "},
    {"expires": None},
])
def test_invalid_approval_states_block(tmp_path, over):
    scan, manifest = _write(tmp_path, _scan(_vuln()), {"active": _active(**over)})
    r = _run(scan, manifest)
    assert r.returncode == 1


def test_missing_scan_fails_closed(tmp_path):
    _, manifest = _write(tmp_path, _scan(_vuln()), {"active": _active()})
    r = _run(tmp_path / "absent.json", manifest)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr


def test_malformed_manifest_fails_closed(tmp_path):
    scan, _ = _write(tmp_path, _scan(_vuln()), {})
    bad = tmp_path / "bad.yaml"
    bad.write_text("active: [unbalanced\n", encoding="utf-8")
    r = _run(scan, bad)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr


def test_stale_exception_entry_blocks(tmp_path):
    """An exempted finding that vanished from the scan means drift -> re-review."""
    scan, manifest = _write(
        tmp_path, _scan(),
        {"active": _active(findings=[
            {"cve": "CVE-2026-0001", "component": "libexpat1",
             "installed": "2.9.0-1"},
            {"cve": "CVE-2026-0002", "component": "gone", "installed": "1.0"}])})
    r = _run(scan, manifest)
    assert r.returncode == 1
    assert "stale exception" in r.stderr


def test_clean_scan_without_exception_passes(tmp_path):
    """No blocking findings at all: nothing to approve, gate passes."""
    scan, manifest = _write(tmp_path, _scan(), {"proposed": _active()})
    r = _run(scan, manifest)
    assert r.returncode == 0


def test_medium_and_low_are_not_blocking(tmp_path):
    scan, manifest = _write(
        tmp_path,
        _scan(_vuln(sev="MEDIUM"), _vuln(cve="CVE-2", pkg="x", sev="LOW")),
        {"proposed": _active()})
    r = _run(scan, manifest)
    assert r.returncode == 0

