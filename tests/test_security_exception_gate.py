"""Regression tests for the exception-aware HIGH/CRITICAL gate.

Every case encodes a fail-closed property: the gate must block unless an
owner-approved, unexpired, image- and revision-bound exception exactly covers
the scanned inventory. A gate that can be made to pass without all of those is
a broken gate.

These exercise the gate as CI calls it -- through `main()` with real files --
not as isolated functions, so the argument plumbing and exit codes are covered
too.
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
sys.path.insert(0, str(ROOT))

from scripts.exception_authorization import content_digest, sign  # noqa: E402

# A SYNTHETIC key used only by these tests. It never protects a real record.
TEST_KEY = b"test-only-exception-key-not-for-production"

IMAGE = "sha256:" + "ab" * 32
REVISION = "584672ba0acee4a90ceb74681bc44d3dbe1e4d68"
NOW = "2026-12-01T12:00:00+00:00"
LAYERS = ["sha256:" + c * 64 for c in "abc"]


def _scan(*findings: dict, revision: str = REVISION) -> dict:
    return {
        "Metadata": {
            "ImageID": IMAGE,
            "ImageConfig": {"config": {"Labels": {
                "org.opencontainers.image.revision": revision}}},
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
        "status": "APPROVED_ACTIVE",
        "owner_approval_ref": "SECEX-2026-001",
        "image": IMAGE,
        "oci_revision": REVISION,
        "expires": "2026-12-31T23:59:59Z",
        "revoked": False,
        "layer_digests": LAYERS,
        "controls": {"uid": "10001", "CapEff": "0" * 16, "NoNewPrivs": "1",
                     "rootfs_read_only": True},
        "findings": [{"cve": "CVE-2026-0001", "component": "libexpat1",
                      "installed": "2.9.0-1"}],
    }
    body.update(over)
    # The record is only genuine if the owner signed its signed fields.
    body["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": sign(body, TEST_KEY),
        "signed_digest": content_digest(body),
        "approved_by": "owner@example.test",
        "approved_at": "2026-11-30T00:00:00Z",
    }
    return {"active": body}


def _resign(record: dict) -> dict:
    """Re-sign a mutated record so tests exercise the *scope* checks, not the
    signature (a real attacker cannot re-sign, so tamper cases skip this)."""
    body = record["active"]
    body["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": sign(body, TEST_KEY),
        "signed_digest": content_digest(body),
        "approved_by": "owner@example.test",
        "approved_at": "2026-11-30T00:00:00Z",
    }
    return record


CONTROLS = {"uid": "10001", "CapEff": "0" * 16, "NoNewPrivs": "1",
            "rootfs_read_only": True}


def _write(tmp_path: Path, scan: dict, manifest: dict, layers=None,
           controls=None) -> tuple[Path, Path, Path, Path, Path]:
    s = tmp_path / "scan.json"
    s.write_text(json.dumps(scan), encoding="utf-8")
    m = tmp_path / "exceptions.yaml"
    m.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    lay = tmp_path / "layers.json"
    lay.write_text(json.dumps(LAYERS if layers is None else layers), encoding="utf-8")
    con = tmp_path / "controls.json"
    con.write_text(json.dumps(CONTROLS if controls is None else controls),
                   encoding="utf-8")
    key = tmp_path / "signing.key"
    key.write_bytes(TEST_KEY)
    return s, m, lay, con, key


def _run(scan: Path, manifest: Path, layers: Path, controls: Path,
         revision: str = REVISION, image: str = IMAGE,
         key: Path | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(GATE), "--trivy", str(scan),
           "--exceptions", str(manifest), "--oci-revision", revision,
           "--layers", str(layers), "--controls", str(controls),
           "--now", NOW, "--image", image]
    if key is not None:
        cmd += ["--signing-key-file", str(key)]
    return subprocess.run(cmd, capture_output=True, text=True)


def test_no_exception_blocks_every_finding(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), {"proposed": _active()["active"]})
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "no active exception" in r.stderr


def test_proposed_block_cannot_authorise(tmp_path):
    """An unapproved `proposed:` block must never be honoured."""
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), {"proposed": _active()["active"]})
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "ignoring 'proposed'" in r.stderr
    assert "no active exception" in r.stderr


def test_approved_exact_match_passes(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 0, r.stderr


def test_expired_exception_blocks(tmp_path):
    s, m, lay, con, key = _write(
        tmp_path, _scan(_vuln()),
        _active(expires="2026-11-30T23:59:59Z"))
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "expired" in r.stderr


def test_revoked_exception_blocks(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active(revoked=True))
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "revoked" in r.stderr


def test_wrong_image_digest_blocks(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    r = _run(s, m, lay, con, image="sha256:" + "cd" * 32, key=key)
    assert r.returncode == 1
    assert "different image" in r.stderr


def test_oci_revision_mismatch_blocks(tmp_path):
    s, m, lay, con, key = _write(
        tmp_path, _scan(_vuln()), _active(oci_revision="0" * 40))
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "oci_revision" in r.stderr


def test_expected_revision_mismatch_blocks(tmp_path):
    """The image must come from the commit being built."""
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    r = _run(s, m, lay, con, revision="9" * 40, key=key)
    assert r.returncode == 1


def test_layer_content_change_blocks(tmp_path):
    """Same digest label, different content under the tag."""
    changed = [LAYERS[0], LAYERS[1], "sha256:" + "f" * 64]
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active(layer_digests=changed))
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "layer_digests" in r.stderr


@pytest.mark.parametrize("severity", ["HIGH", "CRITICAL"])
def test_new_blocking_finding_blocks(tmp_path, severity):
    s, m, lay, con, key = _write(
        tmp_path,
        _scan(_vuln(), _vuln(cve="CVE-2099-9999", pkg="newpkg", sev=severity)),
        _active())
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "UNCOVERED" in r.stderr


def test_newly_available_fix_blocks(tmp_path):
    s, m, lay, con, key = _write(
        tmp_path, _scan(_vuln(fixed="2.10.0-1")), _active())
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "FIX-AVAILABLE" in r.stderr


def test_altered_installed_version_blocks(tmp_path):
    s, m, lay, con, key = _write(
        tmp_path, _scan(_vuln(inst="2.9.0-1")),
        _active(findings=[{"cve": "CVE-2026-0001", "component": "libexpat1",
                           "installed": "9.9.9"}]))
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "VERSION-CHANGED" in r.stderr


def test_control_regression_blocks(tmp_path):
    s, m, lay, con, key = _write(
        tmp_path, _scan(_vuln()), _active(),
        controls=dict(CONTROLS, CapEff="00000000a80425fb"))
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "control" in r.stderr


def test_missing_controls_evidence_blocks(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    r = _run(s, m, lay, tmp_path / "absent-controls.json", key=key)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr


@pytest.mark.parametrize("over", [
    {"status": "revoked"},
    {"status": "proposed"},
    {"owner_approval_ref": None},
    {"owner_approval_ref": "   "},
    {"expires": None},
])
def test_invalid_approval_states_block(tmp_path, over):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active(**over))
    assert _run(s, m, lay, con).returncode == 1


def test_missing_scan_fails_closed(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    r = _run(tmp_path / "absent.json", m, lay, con, key=key)
    assert r.returncode == 1
    assert "not found" in r.stderr
    assert "Traceback" not in r.stderr


def test_malformed_scan_fails_closed(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    s.write_text("{not json", encoding="utf-8")
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr


def test_scan_without_image_metadata_fails_closed(tmp_path):
    s, m, lay, con, key = _write(tmp_path, {"Results": []}, _active())
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "ImageID" in r.stderr


def test_malformed_manifest_fails_closed(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    m.write_text("active: [unbalanced\n", encoding="utf-8")
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr


def test_stale_exception_entry_blocks(tmp_path):
    s, m, lay, con, key = _write(
        tmp_path, _scan(), _active(findings=[
            {"cve": "CVE-2026-0001", "component": "libexpat1", "installed": "2.9.0-1"},
            {"cve": "CVE-2026-0002", "component": "gone", "installed": "1.0"}]))
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1


def test_clean_scan_without_exception_passes(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(), {"proposed": _active()["active"]})
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 0


def test_medium_and_low_are_not_blocking(tmp_path):
    s, m, lay, con, key = _write(
        tmp_path,
        _scan(_vuln(sev="MEDIUM"), _vuln(cve="CVE-2", pkg="x", sev="LOW")),
        {"proposed": _active()["active"]})
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 0


# ---------------------------------------------------------------------------
# Evidence-production failures
#
# The CI gate refuses to pass on absent evidence. These pin the two failure
# modes that produced the misleading "required security evidence missing"
# message: a report that was never written, and one that was written but is
# not a usable scan.
# ---------------------------------------------------------------------------


def test_empty_scan_file_blocks(tmp_path):
    """A zero-byte report is absence, not a clean scan."""
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    s.write_bytes(b"")
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "not valid JSON" in r.stderr


def test_truncated_scan_report_blocks(tmp_path):
    """A half-written report must not be read as a passing scan."""
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    body = json.dumps(_scan(_vuln()))
    s.write_text(body[: len(body) // 2], encoding="utf-8")
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "not valid JSON" in r.stderr


def test_scanner_failure_scan_with_no_results_blocks(tmp_path):
    """The shape Trivy emits when it scanned nothing usable."""
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    s.write_text(json.dumps({"SchemaVersion": 2}), encoding="utf-8")
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "no Results section" in r.stderr


def test_missing_layers_evidence_blocks(tmp_path):
    """Layers are the content identity; without them the image is unbound."""
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active())
    r = _run(s, m, tmp_path / "absent-layers.json", con, key=key)
    assert r.returncode == 1
    assert "layers file not found" in r.stderr


def test_empty_layers_evidence_blocks(tmp_path):
    s, m, lay, con, key = _write(tmp_path, _scan(_vuln()), _active(), layers=[])
    r = _run(s, m, lay, con, key=key)
    assert r.returncode == 1
    assert "layers file is empty" in r.stderr
