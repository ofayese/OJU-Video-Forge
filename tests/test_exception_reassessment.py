"""Reassessment + lifecycle tests for the exception review tool.

The scheduled reviewer must never renew; it must flag expiry, an upstream fix, a
version change, and KEV escalation. Exit 0 means "no action", exit 2 means "act".
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "scripts" / "reassess_security_exceptions.py"
NOW = "2026-12-01T12:00:00+00:00"


def _record(**over):
    body = {
        "exception_id": "SECEX-2026-001",
        "status": "APPROVED_ACTIVE",
        "expires": "2026-12-31T23:59:59Z",
        "cve": ["CVE-2026-0001"],
        "findings": [{"cve": "CVE-2026-0001", "component": "libexpat1",
                      "installed": "2.9.0-1"}],
    }
    body.update(over)
    return {"active": body}


def _run(tmp_path: Path, record: dict, **extra) -> subprocess.CompletedProcess:
    path = tmp_path / "exceptions.yaml"
    path.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    cmd = [sys.executable, str(TOOL), "--exceptions", str(path), "--now", NOW]
    for k, v in extra.items():
        cmd += [f"--{k.replace('_', '-')}", str(v)]
    return subprocess.run(cmd, capture_output=True, text=True)


def test_in_date_record_is_ok(tmp_path):
    r = _run(tmp_path, _record())
    assert r.returncode == 0, r.stderr
    assert "ok:" in r.stdout


def test_due_soon_is_flagged_but_not_failing(tmp_path):
    # 10 days left, inside the 30-day horizon.
    r = _run(tmp_path, _record(expires="2026-12-11T12:00:00Z"))
    assert r.returncode == 0
    assert "DUE SOON" in r.stdout


def test_expired_requires_action(tmp_path):
    r = _run(tmp_path, _record(expires="2026-11-01T00:00:00Z"))
    assert r.returncode == 2
    assert "EXPIRED" in r.stdout


def test_upstream_fix_requires_action(tmp_path):
    tracker = tmp_path / "tracker.json"
    tracker.write_text(json.dumps({
        "libexpat1": {"CVE-2026-0001": {"releases": {
            "trixie": {"status": "resolved", "fixed_version": "2.10.0-1"}}}}
    }), encoding="utf-8")
    r = _run(tmp_path, _record(), debian_tracker=tracker)
    assert r.returncode == 2
    assert "FIX APPEARED" in r.stdout


def test_version_change_is_detected(tmp_path):
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps({"Results": [{"Vulnerabilities": [{
        "VulnerabilityID": "CVE-2026-0001", "PkgName": "libexpat1",
        "InstalledVersion": "3.0.0-1"}]}]}), encoding="utf-8")
    r = _run(tmp_path, _record(), scan=scan)
    assert "VERSION CHANGED" in r.stdout


def test_kev_membership_is_escalated(tmp_path):
    kev = tmp_path / "kev.json"
    kev.write_text(json.dumps({"vulnerabilities": [{"cveID": "CVE-2026-0001"}]}),
                   encoding="utf-8")
    r = _run(tmp_path, _record(), kev=kev)
    assert "CISA KEV" in r.stdout


def test_non_active_record_is_not_reviewed(tmp_path):
    r = _run(tmp_path, _record(status="DRAFT"))
    assert r.returncode == 0
    assert "no review due" in r.stdout
