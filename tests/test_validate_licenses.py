from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import license_authorization as license_auth  # noqa: E402
from scripts import validate_licenses as vl  # noqa: E402

# Test-only signing key. Never protects a real approval; mirrors the pattern in
# tests/test_exception_authorization.py.
KEY = b"test-only-license-approval-key-not-for-production"
APPROVAL_NOW = "2026-12-11T00:00:00Z"


def _license_record(**over):
    """Build a genuinely owner-signed license approval record bound to HEAD."""
    revision = vl._repository_revision() or "0" * 40
    scope_digest = license_auth.scope_content_digest(vl.SCOPE_YAML)
    body = {
        "schema_version": license_auth.SCHEMA_VERSION,
        "approval_id": "LIC-APPROVAL-TEST-001",
        "license_scope_ref": str(vl.SCOPE_YAML),
        "license_scope_digest": scope_digest,
        "scope_paths": ["app/**", "frontend/**"],
        "license": "Apache-2.0",
        "distribution_target": "community",
        "repository_revision": revision,
        "owner": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "expires": "2099-12-31T23:59:59Z",
        "status": "APPROVED_ACTIVE",
        "revoked": False,
        "owner_statement": "I approve the Apache-2.0 Community Edition license for community distribution.",
    }
    body.update(over)
    body["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(body, KEY),
        "signed_digest": license_auth.content_digest(body),
        "approved_by": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "owner_statement": body["owner_statement"],
    }
    return body


def _materialise_approval(tmp_path, record, *, with_key=True):
    record_file = tmp_path / "approval.yaml"
    record_file.write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    key_file = tmp_path / "key"
    if with_key:
        key_file.write_bytes(KEY)
    return record_file, key_file


def _run_release_gate_cli(monkeypatch, record_file, key_file, target="community"):
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--release-gate",
                                      "--target", target,
                                      "--owner-approval-record", str(record_file),
                                      "--owner-signing-key-file", str(key_file)])
    return vl.main()


def _write_scope(tmp_path: Path, entries: list[dict]) -> Path:
    scope = tmp_path / "LICENSE-SCOPE.draft.yaml"
    scope.write_text(
        "license_scope:\n"
        + "".join(
            f"  - path: {e['path']!r}\n    license: {e['license']!r}\n    scope: {e['scope']!r}\n"
            for e in entries
        ),
        encoding="utf-8",
    )
    return scope


def test_load_scope_valid(monkeypatch, tmp_path):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "Apache-2.0", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    entries, findings = vl.load_scope()
    assert len(entries) == 1
    assert entries[0]["license"] == "Apache-2.0"
    assert not any(f.severity == "error" for f in findings)


def test_load_scope_missing(monkeypatch, tmp_path):
    missing = tmp_path / "nope.yaml"
    monkeypatch.setattr(vl, "SCOPE_YAML", missing)
    entries, findings = vl.load_scope()
    assert entries == []
    assert any(f.code == "SCOPE-MISSING" for f in findings)


def test_load_scope_invalid_yaml(monkeypatch, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("license_scope: [\n", encoding="utf-8")
    monkeypatch.setattr(vl, "SCOPE_YAML", bad)
    entries, findings = vl.load_scope()
    assert entries == []
    assert any(f.code == "SCOPE-YAML-INVALID" for f in findings)


def test_load_scope_unknown_license(monkeypatch, tmp_path):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "NonStandard-License", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    entries, findings = vl.load_scope()
    assert any(f.code == "SCOPE-LICENSE-UNKNOWN" for f in findings)


def test_glob_match_starstar():
    assert vl._glob_match("app/**", Path("app/core.py"))
    assert vl._glob_match("app/**", Path("app/sub/deep.py"))
    assert not vl._glob_match("app/**", Path("other/core.py"))
    assert vl._glob_match("requirements*.txt", Path("requirements.lock.txt"))


def test_conflicting_classifications(tmp_path, monkeypatch):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "Apache-2.0", "scope": "community"},
        {"path": "app/secret/**", "license": "Proprietary", "scope": "commercial"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    files = [ROOT / "app" / "secret" / "x.py"]
    findings = vl.check_conflicting_classifications(scope.read_text(encoding="utf-8") and [], files)
    # The scope entries are loaded fresh; simulate entries directly instead.
    import yaml
    doc = yaml.safe_load(scope.read_text(encoding="utf-8"))
    entries = doc["license_scope"]
    findings = vl.check_conflicting_classifications(entries, files)
    assert any(f.code == "PATH-CONFLICT" for f in findings)


def test_unclassified_files(tmp_path, monkeypatch):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "Apache-2.0", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    files = [ROOT / "scripts" / "validate_repository.py"]
    findings = vl.check_unclassified_files(scope.read_text(encoding="utf-8") and [], files)
    import yaml
    doc = yaml.safe_load(scope.read_text(encoding="utf-8"))
    entries = doc["license_scope"]
    findings = vl.check_unclassified_files(entries, files)
    assert any(f.code == "FILE-UNCLASSIFIED" for f in findings)


def test_known_spdx_contains_core():
    assert "Apache-2.0" in vl.KNOWN_SPDX
    assert "MIT" in vl.KNOWN_SPDX
    assert "GPL-3.0-only" in vl.COPYLEFT_SPDX


def test_run_advisory_no_crash(tmp_path, monkeypatch):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "Apache-2.0", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    notices = tmp_path / "notices.md"
    notices.write_text("# Third-Party Notices\n\n**DRAFT — NOT APPROVED — NOT EFFECTIVE**\n", encoding="utf-8")
    monkeypatch.setattr(vl, "THIRD_PARTY_NOTICES", notices)
    models = tmp_path / "models.md"
    models.write_text("# Model Licenses\n\n**DRAFT — NOT APPROVED — NOT EFFECTIVE**\n", encoding="utf-8")
    monkeypatch.setattr(vl, "MODEL_LICENSES", models)
    findings: list = []
    vl.run_advisory([], [], {}, findings)
    # Advisory should never add errors of its own beyond scope findings.
    assert not any(f.severity == "error" for f in findings)


def test_release_gate_requires_authorization(tmp_path, monkeypatch):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "Apache-2.0", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    monkeypatch.setattr(vl, "THIRD_PARTY_NOTICES", tmp_path / "nope.md")
    monkeypatch.setattr(vl, "MODEL_LICENSES", tmp_path / "nope2.md")
    findings: list = []
    vl.run_release_gate([], [], {}, findings, target="community", owner_authorized=False)
    assert any(f.code == "RELEASE-GATE-NOT-AUTHORIZED" for f in findings)


def test_release_gate_invalid_target(tmp_path, monkeypatch):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "Apache-2.0", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    findings: list = []
    vl.run_release_gate([], [], {}, findings, target="moon", owner_authorized=True)
    assert any(f.code == "RELEASE-GATE-INVALID-TARGET" for f in findings)


def test_release_gate_copleft_in_community(tmp_path, monkeypatch):
    scope = _write_scope(tmp_path, [
        {"path": "services/narration/Dockerfile", "license": "GPL-3.0-only", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    files = [ROOT / "services" / "narration" / "Dockerfile"]
    findings: list = []
    vl.run_release_gate(
        yaml.safe_load(scope.read_text(encoding="utf-8"))["license_scope"],
        files, {}, findings, target="community", owner_authorized=True)
    assert any(f.code == "RELEASE-GATE-COPYLEFT" for f in findings)


def test_main_advisory_exits_zero(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--advisory"])
    rc = vl.main()
    assert rc == 0


def test_main_release_gate_without_auth_exits_nonzero(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--release-gate",
                                      "--target", "community"])
    rc = vl.main()
    assert rc == 1


def test_main_release_gate_with_verified_owner_approval_exits_zero(monkeypatch, tmp_path):
    """A genuinely signed owner approval record activates release-gate enforcement."""
    record = _license_record()
    record_file, key_file = _materialise_approval(tmp_path, record)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 0


def test_main_release_gate_forged_bare_owner_authorized_flag_rejected(monkeypatch):
    """The legacy bare --owner-authorized flag is no longer accepted as authorization.

    Supplying it must not bypass the gate: argparse rejects the unknown flag
    (exit 2) rather than treating it as an owner decision.
    """
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--release-gate",
                                      "--target", "community", "--owner-authorized"])
    with pytest.raises(SystemExit) as exc:
        vl.main()
    assert exc.value.code == 2


def test_main_release_gate_without_approval_record_exits_nonzero(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--release-gate",
                                      "--target", "community"])
    rc = vl.main()
    assert rc == 1


def test_main_release_gate_incomplete_authorization_blocks(monkeypatch, tmp_path):
    """Supplying only one of --owner-approval-record / --owner-signing-key-file fails closed."""
    record_file = tmp_path / "approval.yaml"
    record_file.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--release-gate",
                                      "--target", "community",
                                      "--owner-approval-record", str(record_file)])
    rc = vl.main()
    assert rc == 1


def test_main_release_gate_missing_signing_key_blocks(monkeypatch, tmp_path):
    record = _license_record()
    record_file, _ = _materialise_approval(tmp_path, record, with_key=False)
    rc = _run_release_gate_cli(monkeypatch, record_file, tmp_path / "missing.key")
    assert rc == 1


def test_main_release_gate_tampered_signature_blocks(monkeypatch, tmp_path):
    record = _license_record()
    # Mutate the signature after signing: the record is no longer genuine.
    record["authorization"]["signature"] = "0" * 64
    record_file, key_file = _materialise_approval(tmp_path, record)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 1


def test_main_release_gate_expired_approval_blocks(monkeypatch, tmp_path):
    record = _license_record(expires="2026-11-01T00:00:00Z")
    record_file, key_file = _materialise_approval(tmp_path, record)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 1


def test_main_release_gate_revoked_approval_blocks(monkeypatch, tmp_path):
    record = _license_record(status="REVOKED", revoked=True)
    record_file, key_file = _materialise_approval(tmp_path, record)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 1


def test_main_release_gate_mismatched_revision_blocks(monkeypatch, tmp_path):
    record = _license_record(repository_revision="0" * 40)
    record_file, key_file = _materialise_approval(tmp_path, record)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 1


def test_main_release_gate_mismatched_target_blocks(monkeypatch, tmp_path):
    record = _license_record(distribution_target="commercial")
    record_file, key_file = _materialise_approval(tmp_path, record)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file, target="community")
    assert rc == 1


def test_main_release_gate_mismatched_scope_blocks(monkeypatch, tmp_path):
    record = _license_record(license_scope_ref="docs/licensing-proposal/other.yaml")
    record_file, key_file = _materialise_approval(tmp_path, record)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 1


def test_main_release_gate_scope_content_modified_blocks(monkeypatch, tmp_path):
    """Changing the scope file contents invalidates the record even when the
    path is unchanged (cryptographic content binding)."""
    scope_copy = tmp_path / "LICENSE-SCOPE.draft.yaml"
    scope_copy.write_text(vl.SCOPE_YAML.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(vl, "SCOPE_YAML", scope_copy)
    record = _license_record()
    record_file, key_file = _materialise_approval(tmp_path, record)
    # Modify the scope file content without changing its path.
    scope_copy.write_text(
        scope_copy.read_text(encoding="utf-8")
        + "\n# post-signature edit that must not be honored\n",
        encoding="utf-8",
    )
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 1


def test_main_release_gate_attacker_key_signature_blocks(monkeypatch, tmp_path):
    """A signature made with an attacker-controlled key must not authorize
    release-gate enforcement when verification uses the owner's trusted key."""
    record = _license_record()
    attacker_key = b"attacker-controlled-key-not-trusted"
    record["authorization"]["signature"] = license_auth.sign(record, attacker_key)
    record["authorization"]["signed_digest"] = license_auth.content_digest(record)
    record_file = tmp_path / "approval.yaml"
    record_file.write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    # Verification uses the owner key, which does not match the attacker's
    # signature -> fail closed.
    key_file = tmp_path / "key"
    key_file.write_bytes(KEY)
    rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
    assert rc == 1


def test_main_release_gate_draft_status_blocks(monkeypatch, tmp_path):
    """Only APPROVED_ACTIVE may authorize; DRAFT / PENDING_OWNER_APPROVAL fail closed."""
    for status in ("DRAFT", "PENDING_OWNER_APPROVAL", "EXPIRED", "REMEDIATED"):
        record = _license_record(status=status)
        record_file, key_file = _materialise_approval(tmp_path, record)
        rc = _run_release_gate_cli(monkeypatch, record_file, key_file)
        assert rc == 1, f"status {status} should be rejected"


def test_verify_owner_approval_unsupported_schema_version_blocks(tmp_path):
    """A legacy record under an older schema that cannot establish
    license-scope content binding is rejected."""
    record = _license_record(schema_version=99)
    # Re-sign so the signature is valid over schema_version=99 content.
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("schema version" in p.lower() for p in problems)


def test_verify_owner_approval_malformed_yaml_blocks(tmp_path):
    tmp_path.joinpath("approval.yaml").write_text("active: [broken\n", encoding="utf-8")
    tmp_path.joinpath("key").write_bytes(KEY)
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", tmp_path / "key", "community", vl.SCOPE_YAML)
    assert not ok


def test_advisory_ignores_approval_record_and_never_blocks(monkeypatch, tmp_path):
    """Advisory mode stays read-only and non-blocking even with an approval record present."""
    record = _license_record()
    record_file, key_file = _materialise_approval(tmp_path, record)
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--advisory",
                                      "--owner-approval-record", str(record_file),
                                      "--owner-signing-key-file", str(key_file)])
    rc = vl.main()
    assert rc == 0


def test_license_authorization_verify_direct():
    record = _license_record()
    good = license_auth.Authorization(
        "hmac-sha256", record["authorization"]["signature"],
        record["authorization"]["signed_digest"],
        record["authorization"]["approved_by"],
        record["authorization"]["approved_at"],
        record["authorization"]["owner_statement"],
    )
    assert license_auth.verify(record, good, KEY) == []
    bad = license_auth.Authorization("hmac-sha256", "deadbeef",
                                     record["authorization"]["signed_digest"])
    assert license_auth.verify(record, bad, KEY)


def test_run_release_gate_requires_verified_authorization(tmp_path, monkeypatch):
    scope = _write_scope(tmp_path, [
        {"path": "app/**", "license": "Apache-2.0", "scope": "community"},
    ])
    monkeypatch.setattr(vl, "SCOPE_YAML", scope)
    monkeypatch.setattr(vl, "THIRD_PARTY_NOTICES", tmp_path / "nope.md")
    monkeypatch.setattr(vl, "MODEL_LICENSES", tmp_path / "nope2.md")
    findings: list = []
    vl.run_release_gate([], [], {}, findings, target="community", owner_authorized=False)
    assert any(f.code == "RELEASE-GATE-NOT-AUTHORIZED" for f in findings)


def test_verify_owner_approval_tampered_scope_blocks(tmp_path, monkeypatch):
    record = _license_record(license_scope_ref="docs/licensing-proposal/other.yaml")
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("license_scope_ref" in p for p in problems)


def test_verify_owner_approval_missing_key_fails_closed(tmp_path, monkeypatch):
    record = _license_record()
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", None, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("signing key" in p.lower() for p in problems)


def test_verify_owner_approval_lifecycle_tampering_blocks(tmp_path):
    """Changing status/revoked without re-signing is caught by the HMAC."""
    record = _license_record(status="REVOKED", revoked=True)
    # Re-sign with the original (now-stale) signature but altered lifecycle:
    # flipping revoked to False without the key should fail because revoked is
    # an HMAC-signed field.
    record["revoked"] = False
    record["status"] = "APPROVED_ACTIVE"
    # Do NOT re-sign; the existing signature covers the old lifecycle values.
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("signature" in p.lower() for p in problems)


def test_verify_owner_approval_blank_scope_ref_blocks(tmp_path):
    """A missing or blank license_scope_ref is rejected outright."""
    record = _license_record(license_scope_ref="")
    # Re-sign over the blank ref so the signature itself is valid.
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("license_scope_ref missing" in p for p in problems)


def test_verify_owner_approval_relative_scope_ref_resolves(tmp_path):
    """A repo-relative license_scope_ref is resolved against the repository root."""
    record = _license_record()
    record["license_scope_ref"] = "docs/licensing-proposal/LICENSE-SCOPE.draft.yaml"
    record["license_scope_digest"] = license_auth.scope_content_digest(vl.SCOPE_YAML)
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert ok, problems


def test_verify_owner_approval_mismatched_relative_scope_ref_blocks(tmp_path):
    """A repo-relative license_scope_ref pointing at the wrong file is rejected."""
    record = _license_record()
    record["license_scope_ref"] = "docs/licensing-proposal/other.yaml"
    record["license_scope_digest"] = license_auth.scope_content_digest(vl.SCOPE_YAML)
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("license_scope_ref" in p for p in problems)


def test_verify_owner_approval_future_approved_at_blocks(tmp_path):
    """An approved_at in the future is rejected."""
    record = _license_record(approved_at="2099-12-31T23:59:59Z")
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": record["approved_at"],
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("future" in p.lower() for p in problems)


def test_verify_owner_approval_missing_approved_at_blocks(tmp_path):
    """A missing approved_at is rejected."""
    record = _license_record()
    del record["approved_at"]
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("approved_at" in p.lower() for p in problems)


def test_verify_owner_approval_timezone_less_expiry_blocks(tmp_path):
    """A timezone-less expires value is rejected."""
    record = _license_record(expires="2099-12-31T23:59:59")
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": APPROVAL_NOW,
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("timezone-less" in p.lower() for p in problems)


def test_verify_owner_approval_timezone_less_approved_at_blocks(tmp_path):
    """A timezone-less approved_at value is rejected."""
    record = _license_record(approved_at="2026-12-11T00:00:00")
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": license_auth.sign(record, KEY),
        "signed_digest": license_auth.content_digest(record),
        "approved_by": "owner@example.test",
        "approved_at": record["approved_at"],
        "owner_statement": record["owner_statement"],
    }
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("timezone-less" in p.lower() for p in problems)


def test_verify_owner_approval_statement_mismatch_blocks(tmp_path):
    """The authorization block's owner_statement must match the signed statement."""
    record = _license_record()
    # Tamper with the unsigned authorization-block statement only.
    record["authorization"]["owner_statement"] = "I approve something else entirely."
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", KEY, "community", vl.SCOPE_YAML)
    assert not ok
    assert any("owner_statement" in p.lower() for p in problems)


def test_verify_owner_approval_env_var_key_source(monkeypatch, tmp_path):
    """The LICENSE_APPROVAL_SIGNING_KEY env var provides the verification key."""
    monkeypatch.setenv("LICENSE_APPROVAL_SIGNING_KEY", KEY.decode("utf-8"))
    record = _license_record()
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", None, "community", vl.SCOPE_YAML)
    assert ok, problems


def test_verify_owner_approval_env_var_key_file_source(monkeypatch, tmp_path):
    """The LICENSE_APPROVAL_SIGNING_KEY_FILE env var provides the key file path."""
    key_file = tmp_path / "env_key"
    key_file.write_bytes(KEY)
    monkeypatch.setenv("LICENSE_APPROVAL_SIGNING_KEY_FILE", str(key_file))
    record = _license_record()
    tmp_path.joinpath("approval.yaml").write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    ok, problems = vl.verify_owner_approval(
        tmp_path / "approval.yaml", None, "community", vl.SCOPE_YAML)
    assert ok, problems


def test_json_output(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--advisory", "--json"])
    vl.main()
    out = capsys.readouterr().out
    data = json.loads(out.split("\n{", 1)[-1]) if "{" in out else []
    assert isinstance(data, list)


def test_cross_check_notices_reads_lockfiles():
    manifests = vl.load_dependency_manifests()
    assert isinstance(manifests, dict)
    # At least one Python lockfile should be present.
    assert any(k.endswith(".txt") for k in manifests)


def test_verify_models_reports_bundled(tmp_path, monkeypatch):
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "kokoro").mkdir()
    monkeypatch.setattr(vl, "MODEL_LICENSES", tmp_path / "nope.md")
    monkeypatch.setattr(vl, "ROOT", tmp_path)
    findings: list = []
    vl.verify_models(findings)
    assert any(f.code == "MODELS-MISSING" for f in findings)


def test_tracked_files_returns_list():
    files = vl.tracked_files()
    assert isinstance(files, list)
    assert len(files) > 0
    assert all(isinstance(p, Path) for p in files)


def test_render_human_and_json():
    findings = [vl.Finding("error", "TEST-CODE", "test message", path="x.py", detail="d")]
    human = vl._render_human(findings)
    assert "TEST-CODE" in human
    assert "x.py" in human
    js = vl._render_json(findings)
    data = json.loads(js)
    assert data[0]["code"] == "TEST-CODE"


def test_scope_yaml_integration(monkeypatch):
    """End-to-end: load the real scope YAML and confirm it parses."""
    entries, findings = vl.load_scope()
    assert len(entries) > 0
    assert not any(f.severity == "error" for f in findings)
    # Confirm community Apache-2.0 entries exist.
    assert any(e.get("license") == "Apache-2.0" and e.get("scope") == "community"
               for e in entries)


def test_inventory_covers_known_paths():
    """The real LICENSE-SCOPE covers key repository paths."""
    entries, _ = vl.load_scope()
    paths = [e.get("path", "") for e in entries]
    assert any("app" in p for p in paths)
    assert any("frontend" in p for p in paths)
    assert any("services/narration" in p for p in paths)
