from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import validate_licenses as vl  # noqa: E402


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


def test_main_release_gate_with_auth_exits_zero(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["validate_licenses.py", "--release-gate",
                                      "--target", "community", "--owner-authorized"])
    rc = vl.main()
    assert rc == 0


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
