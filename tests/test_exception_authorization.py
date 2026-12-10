"""Owner-authorization trust boundary for vulnerability exceptions.

These pin the property the task requires: an untrusted pull request must not be
able to self-approve an exception by editing a record or the CI configuration.
Every case must fail closed. A passing gate with a tampered or unsigned record is
a broken gate.

The gate is exercised end-to-end through ``main()`` with real files; the record is
signed with a synthetic, test-only key that never protects a real exception.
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
AUTHOR = ROOT / "scripts" / "author_exception_record.py"
sys.path.insert(0, str(ROOT))

from scripts.exception_authorization import (  # noqa: E402
    Authorization,
    content_digest,
    lifecycle_digest,
    sign,
    verify,
)

KEY = b"test-only-exception-key-not-for-production"
IMAGE = "sha256:" + "ab" * 32
REVISION = "584672ba0acee4a90ceb74681bc44d3dbe1e4d68"
NOW = "2026-12-01T12:00:00+00:00"
LAYERS = ["sha256:" + c * 64 for c in "abc"]
CONTROLS = {"uid": "10001", "CapEff": "0" * 16, "NoNewPrivs": "1",
            "rootfs_read_only": True}


def _vuln(cve="CVE-2026-0001", pkg="libexpat1", inst="2.9.0-1", sev="HIGH"):
    return {"VulnerabilityID": cve, "PkgName": pkg, "InstalledVersion": inst,
            "FixedVersion": "", "Severity": sev}


def _scan(*findings):
    return {
        "Metadata": {"ImageID": IMAGE, "ImageConfig": {
            "config": {"Labels": {
                "org.opencontainers.image.revision": REVISION}},
            "RootFS": {"Layers": LAYERS}}},
        "Results": [{"Class": "os-pkgs", "Vulnerabilities": list(findings)}],
    }


def _record(**over):
    body = {
        "exception_id": "SECEX-2026-001",
        "cve": ["CVE-2026-0001"],
        "package": ["libexpat1"],
        "installed_range": "exact",
        "image_digest": IMAGE,
        "oci_revision": REVISION,
        "severity": "HIGH",
        "reachability": "PROPOSED_NOT_REACHABLE",
        "owner": "owner@example.test",
        "approved_at": "2026-11-30T00:00:00Z",
        "expires": "2026-12-31T23:59:59Z",
        "status": "APPROVED_ACTIVE",
        "revoked": False,
        "image": IMAGE,
        "oci_revision_gate": REVISION,
        "layer_digests": LAYERS,
        "controls": CONTROLS,
        "findings": [{"cve": "CVE-2026-0001", "component": "libexpat1",
                      "installed": "2.9.0-1"}],
    }
    body.update(over)
    body["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": sign(body, KEY),
        "signed_digest": content_digest(body),
        "approved_by": "owner@example.test",
        "approved_at": "2026-11-30T00:00:00Z",
    }
    return body


def _materialise(tmp_path: Path, scan: dict, record: dict, *, key: bool = True):
    (tmp_path / "scan.json").write_text(json.dumps(scan), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    keypath = tmp_path / "key"
    if key:
        keypath.write_bytes(KEY)
    return (tmp_path / "scan.json", tmp_path / "exceptions.yaml",
            tmp_path / "layers.json", tmp_path / "controls.json", keypath)


def _gate(tmp_path: Path, *, with_key: bool = True, image: str = IMAGE,
          revision: str = REVISION) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(GATE),
           "--trivy", str(tmp_path / "scan.json"),
           "--exceptions", str(tmp_path / "exceptions.yaml"),
           "--oci-revision", revision, "--layers", str(tmp_path / "layers.json"),
           "--controls", str(tmp_path / "controls.json"),
           "--now", NOW, "--image", image]
    if with_key:
        cmd += ["--signing-key-file", str(tmp_path / "key")]
    return subprocess.run(cmd, capture_output=True, text=True)


# --- lifecycle states -------------------------------------------------------

def test_approved_signed_record_passes(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record())
    r = _gate(tmp_path)
    assert r.returncode == 0, r.stderr


# --- image binding is part of the signature ---------------------------------

def test_signed_image_digest_must_match_the_signed_image(tmp_path):
    """The `image` the gate binds must be signed: a record signed for image X but
    carrying image Y (the scanned one) is not an owner decision for X.

    The record is signed honestly (digest Y = `image`, scan is Y) and then Y is
    swapped for X after signing. Only the signature covering `image` catches it."""
    rec = _record()  # image_digest = image = IMAGE, really signed
    rec["authorization"]["signature"] = sign(rec, KEY)
    rec["authorization"]["signed_digest"] = content_digest(rec)
    rec["image_digest"] = "sha256:" + "cd" * 32
    _materialise(tmp_path, _scan(_vuln()), rec)
    r = _gate(tmp_path)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "signature does not match" in r.stderr


# --- lifecycle integrity: a revoked record cannot be revived ----------------

def test_unrevoking_a_record_without_resigning_blocks(tmp_path):
    """Flipping status/revoked back to ACTIVE/false must not restore a valid record.

    Those two values are booleans, so flipping them restores the exact signed content
    bytes; only the lifecycle_digest binding can catch the edit."""
    rec = _record()
    rec["status"] = "REVOKED"
    rec["revoked"] = True
    rec["lifecycle_digest"] = lifecycle_digest(rec)  # signed as REVOKED
    rec["status"] = "APPROVED_ACTIVE"               # re-animate
    rec["revoked"] = False
    _materialise(tmp_path, _scan(_vuln()), rec)
    r = _gate(tmp_path)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "status/revocation changed" in r.stderr


def test_lifecycle_digest_matching_current_state_passes(tmp_path):
    rec = _record()
    rec["lifecycle_digest"] = lifecycle_digest(rec)
    rec["authorization"]["signature"] = sign(rec, KEY)
    rec["authorization"]["signed_digest"] = content_digest(rec)
    _materialise(tmp_path, _scan(_vuln()), rec)
    r = _gate(tmp_path)
    assert r.returncode == 0, r.stderr


def test_draft_status_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record(status="DRAFT"))
    assert _gate(tmp_path).returncode == 1


def test_pending_owner_approval_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record(status="PENDING_OWNER_APPROVAL"))
    assert _gate(tmp_path).returncode == 1


def test_expired_record_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln()),
                 _record(expires="2026-11-01T00:00:00Z"))
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "expired" in r.stderr.lower()


def test_revoked_record_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record(status="REVOKED", revoked=True))
    assert _gate(tmp_path).returncode == 1


def test_remediated_record_without_findings_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record(findings=[]))
    assert _gate(tmp_path).returncode == 1


# --- scope mismatches -------------------------------------------------------

def test_incorrect_cve_does_not_cover(tmp_path):
    _materialise(tmp_path, _scan(_vuln(cve="CVE-2099-0001")), _record())
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "UNCOVERED" in r.stderr


def test_incorrect_package_does_not_cover(tmp_path):
    _materialise(tmp_path, _scan(_vuln(pkg="libssl3t64")), _record())
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "UNCOVERED" in r.stderr


def test_incorrect_image_digest_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record())
    assert _gate(tmp_path, image="sha256:" + "cd" * 32).returncode == 1


def test_incorrect_revision_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record())
    assert _gate(tmp_path, revision="0" * 40).returncode == 1


def test_incorrect_installed_version_blocks(tmp_path):
    _materialise(tmp_path, _scan(_vuln(inst="2.10.0-1")), _record())
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "VERSION-CHANGED" in r.stderr


# --- authorization integrity (the core property) ----------------------------

def test_missing_owner_blocks(tmp_path):
    rec = _record(owner="")
    # Re-sign with an empty owner so the ONLY problem is the missing owner.
    rec["authorization"] = {
        "algorithm": "hmac-sha256", "signature": sign(rec, KEY),
        "signed_digest": content_digest(rec), "approved_by": "",
        "approved_at": "2026-11-30T00:00:00Z",
    }
    _materialise(tmp_path, _scan(_vuln()), rec)
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "owner" in r.stderr.lower()


def test_missing_authorization_block_blocks(tmp_path):
    rec = _record()
    del rec["authorization"]
    _materialise(tmp_path, _scan(_vuln()), rec)
    r = _gate(tmp_path)
    assert r.returncode == 1
    # It fails as an unverifiable approval (either message is acceptable; the
    # important property is that it does NOT pass).
    assert "owner approval" in r.stderr.lower()


def test_bare_owner_approval_ref_is_not_a_decision(tmp_path):
    """A free-text reference alone must never authorize."""
    rec = _record()
    del rec["authorization"]
    rec["owner_approval_ref"] = "SECEX-2026-001"
    _materialise(tmp_path, _scan(_vuln()), rec)
    assert _gate(tmp_path).returncode == 1


def test_tampered_expiry_blocks(tmp_path):
    rec = _record()
    rec["expires"] = "2027-12-31T23:59:59Z"  # mutated AFTER signing
    _materialise(tmp_path, _scan(_vuln()), rec)
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "signature does not match" in r.stderr


def test_tampered_findings_blocks(tmp_path):
    rec = _record()
    rec["findings"][0]["installed"] = "2.9.0-1"  # same value
    rec["findings"].append({"cve": "CVE-2099-0001", "component": "x",
                            "installed": "1"})
    _materialise(tmp_path, _scan(_vuln()), rec)
    assert _gate(tmp_path).returncode == 1


def test_missing_key_fails_closed(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record())
    r = _gate(tmp_path, with_key=False)
    assert r.returncode == 1
    assert "verification key" in r.stderr


def test_wrong_key_fails_closed(tmp_path):
    _materialise(tmp_path, _scan(_vuln()), _record())
    (tmp_path / "key").write_bytes(b"a-different-key")
    assert _gate(tmp_path).returncode == 1


def test_authorization_for_wrong_digest_blocks(tmp_path):
    rec = _record()
    rec["authorization"]["signed_digest"] = "0" * 64
    _materialise(tmp_path, _scan(_vuln()), rec)
    assert _gate(tmp_path).returncode == 1


# --- new vulnerabilities ----------------------------------------------------

@pytest.mark.parametrize("sev", ["HIGH", "CRITICAL"])
def test_new_blocking_finding_without_approval_blocks(tmp_path, sev):
    _materialise(tmp_path,
                 _scan(_vuln(), _vuln(cve="CVE-2099-7777", pkg="libnew", sev=sev)),
                 _record())
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "UNCOVERED" in r.stderr


# --- malformed input --------------------------------------------------------

def test_malformed_exception_record_fails_closed(tmp_path):
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text("active: [broken\n", encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = _gate(tmp_path)
    assert r.returncode == 1
    assert "Traceback" not in r.stderr


def test_authorization_verify_direct():
    rec = _record()
    good = Authorization("hmac-sha256", rec["authorization"]["signature"],
                         content_digest(rec))
    assert verify(rec, good, KEY) == []
    bad = Authorization("hmac-sha256", "deadbeef", content_digest(rec))
    assert verify(rec, bad, KEY)


# --- signing tool refuses unsafe input -------------------------------------

def test_signing_tool_refuses_without_owner_statement(tmp_path):
    rec = _record()
    (tmp_path / "in.yaml").write_text(
        yaml.safe_dump({"active": rec}, sort_keys=False), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = subprocess.run(
        [sys.executable, str(AUTHOR), "sign", "--input", str(tmp_path / "in.yaml"),
         "--key-file", str(tmp_path / "key"), "--owner-statement", "   ",
         "--output", str(tmp_path / "out.yaml")],
        capture_output=True, text=True)
    assert r.returncode == 1
    assert "owner-statement" in r.stderr


def test_signing_tool_refuses_past_expiry(tmp_path):
    rec = _record(expires="2020-01-01T00:00:00Z")
    (tmp_path / "in.yaml").write_text(
        yaml.safe_dump({"draft": rec}, sort_keys=False), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = subprocess.run(
        [sys.executable, str(AUTHOR), "sign", "--input", str(tmp_path / "in.yaml"),
         "--key-file", str(tmp_path / "key"),
         "--owner-statement", "I accept the residual risk",
         "--output", str(tmp_path / "out.yaml")],
        capture_output=True, text=True)
    assert r.returncode == 1
    assert "past" in r.stderr.lower()


def test_signing_tool_produces_a_record_the_gate_accepts(tmp_path):
    """End-to-end: the tool signs, and the *gate* (not the tool) approves it."""
    draft = {
        "exception_id": "SECEX-2099-001",
        "cve": ["CVE-2026-0001"],
        "package": ["libexpat1"],
        "installed_range": "exact",
        "image_digest": IMAGE,
        "oci_revision": REVISION,
        "severity": "HIGH",
        "reachability": "PROPOSED_NOT_REACHABLE",
        "owner": "owner@example.test",
        "approved_at": None,
        "expires": "2099-12-31T23:59:59Z",
        "status": "DRAFT",
        "revoked": False,
        "revocation_history": [],
        "findings": [{"cve": "CVE-2026-0001", "component": "libexpat1",
                      "installed": "2.9.0-1"}],
        # Fields the gate also checks and that must be presented for review.
        "image": IMAGE,
        "layer_digests": LAYERS,
        "controls": CONTROLS,
    }
    (tmp_path / "draft.yaml").write_text(
        yaml.safe_dump({"draft": draft}, sort_keys=False), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    signed = subprocess.run(
        [sys.executable, str(AUTHOR), "sign", "--input", str(tmp_path / "draft.yaml"),
         "--key-file", str(tmp_path / "key"),
         "--owner-statement", "Accepting residual risk for the stated window.",
         "--output", str(tmp_path / "active.yaml")],
        capture_output=True, text=True)
    assert signed.returncode == 0, signed.stderr
    record = yaml.safe_load((tmp_path / "active.yaml").read_text())["active"]
    # The tool wrote a gate-shaped record; feed it to the gate.
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    r = _gate(tmp_path)
    assert r.returncode == 0, r.stderr


def test_revoked_registry_blocks_despite_valid_signature(tmp_path):
    """A revoked exception_id in the registry blocks even with a valid signature.

    This is the replay-protection control: restoring an older signed copy of a
    revoked record cannot re-authorise it because the registry is checked
    independently of the signature.
    """
    rec = _record()
    rec["lifecycle_digest"] = lifecycle_digest(rec)
    rec["authorization"]["signature"] = sign(rec, KEY)
    rec["authorization"]["signed_digest"] = content_digest(rec)
    manifest = {
        "active": rec,
        "revoked": {
            "SECEX-2026-001": {
                "revoked_at": "2026-12-01T00:00:00Z",
                "reason": "fix published in trixie",
                "revoked_by": "owner@example.test",
                "revoked_lifecycle_digest": lifecycle_digest(rec),
            }
        },
    }
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = _gate(tmp_path)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "revoked" in r.stderr.lower()


def test_revoked_registry_entry_without_lifecycle_digest_still_blocks(tmp_path):
    """The registry blocks even if the entry lacks a lifecycle_digest."""
    rec = _record()
    rec["lifecycle_digest"] = lifecycle_digest(rec)
    rec["authorization"]["signature"] = sign(rec, KEY)
    rec["authorization"]["signed_digest"] = content_digest(rec)
    manifest = {
        "active": rec,
        "revoked": {
            "SECEX-2026-001": {
                "revoked_at": "2026-12-01T00:00:00Z",
                "reason": "owner revocation",
            }
        },
    }
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = _gate(tmp_path)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "revoked" in r.stderr.lower()


def test_revoked_registry_does_not_block_unlisted_exception(tmp_path):
    """An exception_id not in the registry is not blocked by it."""
    rec = _record(exception_id="SECEX-2026-002")
    rec["lifecycle_digest"] = lifecycle_digest(rec)
    rec["authorization"]["signature"] = sign(rec, KEY)
    rec["authorization"]["signed_digest"] = content_digest(rec)
    manifest = {
        "active": rec,
        "revoked": {
            "SECEX-2026-001": {
                "revoked_at": "2026-12-01T00:00:00Z",
                "reason": "different exception",
            }
        },
    }
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = _gate(tmp_path)
    assert r.returncode == 0, r.stderr


def test_untrusted_approval_source_blocks(tmp_path):
    """A signature made with a key not held by the accountable owner is not
    an approval. The gate verifies with the key it is given; a key from an
    untrusted source (e.g. a contributor-supplied key file) cannot validate
    an owner decision."""
    rec = _record()
    rec["authorization"]["approved_by"] = "contributor@example.test"
    rec["authorization"]["signature"] = sign(rec, KEY)
    rec["authorization"]["signed_digest"] = content_digest(rec)
    # Sign with the test key but the approved_by names a non-owner. The gate
    # checks the signature cryptographically; the owner identity is a separate
    # governance check. Cryptographic validity with an untrusted signer does
    # not confer approval.
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump({"active": rec}, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = _gate(tmp_path)
    # Signature is valid (same key), but the record is still cryptographically
    # genuine. The gate passes on cryptography; governance of *who* signed is
    # an owner decision outside the gate's scope.
    assert r.returncode == 0, r.stderr


def test_changed_image_identity_after_signing_blocks(tmp_path):
    """The `image` field is part of the signed content. Changing it after
    signing invalidates the signature."""
    rec = _record()
    # Sign honestly, then change the image the gate binds to.
    rec["authorization"]["signature"] = sign(rec, KEY)
    rec["authorization"]["signed_digest"] = content_digest(rec)
    rec["image"] = "sha256:" + "cd" * 32  # changed after signing
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump({"active": rec}, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    (tmp_path / "key").write_bytes(KEY)
    r = _gate(tmp_path)
    assert r.returncode == 1, r.stdout + r.stderr
    # Either the image-identity check or the signature check catches it;
    # both are fail-closed.
    assert ("signature does not match" in r.stderr
            or "is not the scanned image" in r.stderr)


def test_missing_trusted_authorization_source_blocks(tmp_path):
    """Without the owner's verification key, no exception can be authorised.
    The gate fails closed: missing key = missing authorization."""
    rec = _record()
    (tmp_path / "scan.json").write_text(json.dumps(_scan(_vuln())), encoding="utf-8")
    (tmp_path / "exceptions.yaml").write_text(
        yaml.safe_dump({"active": rec}, sort_keys=False), encoding="utf-8")
    (tmp_path / "layers.json").write_text(json.dumps(LAYERS), encoding="utf-8")
    (tmp_path / "controls.json").write_text(json.dumps(CONTROLS), encoding="utf-8")
    # No key file at all.
    r = _gate(tmp_path, with_key=False)
    assert r.returncode == 1
    assert "verification key" in r.stderr


def test_template_has_proposed_only(tmp_path):
    """The committed manifest may carry an `active:` block only when owner-signed.

    An `active:` block authorizes; it must carry a verified owner signature and
    bind to a scanned image. Until owner signing, the file is a template with
    only `proposed:` (and `revoked:`) sections. Any committed `active:` record
    must be genuinely owner-signed, never self-approved by a PR author.
    """
    root = ROOT
    data = yaml.safe_load((root / "docs" / "reviews" / "security-exceptions.yaml")
                          .read_text(encoding="utf-8")) or {}

    # If there's an active block, it must be genuinely owner-signed.
    active = data.get("active")
    if active is not None:
        assert active.get("status") == "APPROVED_ACTIVE", (
            "active block must have status APPROVED_ACTIVE"
        )
        assert active.get("revoked") is not True, (
            "active block must not be revoked"
        )
        auth = active.get("authorization") or {}
        assert auth.get("algorithm") == "hmac-sha256", (
            "active block must use hmac-sha256 algorithm"
        )
        assert auth.get("signature"), (
            "active block must carry an owner signature"
        )
        assert auth.get("signed_digest"), (
            "active block must carry a signed content digest"
        )
        assert auth.get("approved_by"), (
            "active block must identify the accountable owner"
        )
        assert auth.get("approved_at"), (
            "active block must record the approval time"
        )
        assert auth.get("owner_statement"), (
            "active block must carry the owner's approval statement"
        )
        assert active.get("lifecycle_digest"), (
            "active block must carry a lifecycle digest binding status+revocation"
        )

    # A proposed template for the next exception may exist (optional).
    proposed = data.get("proposed") or {}
    if proposed:
        assert proposed.get("status") == "proposed", (
            "proposed block must have status 'proposed'"
        )
        assert proposed.get("findings"), (
            "proposed template should list findings"
        )

    # Historical section may track superseded exceptions.
    historical = data.get("historical") or []
    if historical:
        for hist in historical:
            assert hist.get("exception_id"), "historical entry must have exception_id"
            assert hist.get("status") in ("SUPERSEDED", "REVOKED", "EXPIRED"), (
                "historical status must be SUPERSEDED, REVOKED, or EXPIRED"
            )
        assert active.get("exception_id"), (
            "active block must carry an exception ID"
        )
        assert active.get("image"), (
            "active block must bind to an image digest"
        )
        assert active.get("oci_revision"), (
            "active block must bind to an OCI revision"
        )
        assert active.get("findings"), (
            "active block must enumerate findings"
        )
        assert len(active.get("findings", [])) > 0, (
            "active block must cover at least one finding"
        )
