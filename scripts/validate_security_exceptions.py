"""Exception-aware HIGH/CRITICAL gate (CANDIDATE — NOT WIRED INTO CI).

Contract (fail-closed; the blocking gate is never widened to informational):
  * Every HIGH/CRITICAL finding in the Trivy report blocks unless it is covered
    by an ACTIVE exception.
  * An exception is active only when ALL of:
      - status == "approved"
      - owner_approval_ref is a non-empty string
      - revoked is false/absent
      - image digest == scanned image digest
      - oci_revision == scanned OCI revision label
      - expires is in the future
      - every enumerated finding's installed version == scanned installed version
  * An exempted finding whose FixedVersion became non-empty blocks (a fix is
    now available -> remediation, not exception).
  * Manifest->scan drift in either direction blocks.
  * Any manifest/scan read or parse error exits 1 (no traceback-and-hope).

Fixes vs scripts/validate_security_exceptions.py:
  1. Reads the approved payload from "active" only; "proposed" is never
     honoured. (The old loader did `data.get("proposed") or data.get("active")`,
     so a `proposed:` block shadowed an approved `active:` block.)
  2. Compares installed versions (old code ignored them entirely).
  3. Fails when a fix becomes available for an exempted CVE.
  4. Validates OCI revision binding in addition to the digest.
  5. Treats missing/malformed inputs as exit 1 without a traceback.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("PyYAML is required", file=sys.stderr)
    raise SystemExit(2)

BLOCKING = {"HIGH", "CRITICAL"}
# Manifest keys that must never be honoured as an approval.
NON_APPROVAL_KEYS = ("proposed", "draft", "example")


class GateError(Exception):
    """Any input problem that must fail the gate closed."""


def parse_now(value: str | None) -> datetime:
    if value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise GateError(f"--now is not ISO-8601: {value!r}") from exc
    return datetime.now(timezone.utc)


def load_scan(path: Path) -> tuple[str | None, str | None, dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GateError(f"vulnerability scan not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise GateError(f"vulnerability scan is not valid JSON: {path}") from exc
    meta = data.get("Metadata") or {}
    image = meta.get("ImageID")
    labels = ((meta.get("ImageConfig") or {}).get("config") or {}).get("Labels") or {}
    revision = labels.get("org.opencontainers.image.revision")
    findings: dict[tuple[str, str], dict] = {}
    for result in data.get("Results", []) or []:
        for v in result.get("Vulnerabilities") or []:
            if v.get("Severity") not in BLOCKING:
                continue
            key = (v.get("VulnerabilityID"), v.get("PkgName"))
            findings[key] = {
                "cve": v.get("VulnerabilityID"),
                "component": v.get("PkgName"),
                "installed": v.get("InstalledVersion"),
                "fixed": v.get("FixedVersion") or None,
                "severity": v.get("Severity"),
            }
    return image, revision, findings


def load_manifest(path: Path) -> dict:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise GateError(f"exception manifest not found: {path}") from exc
    try:
        data = yaml.safe_load(raw) or {}
    except yaml.YAMLError as exc:
        raise GateError(f"exception manifest is not valid YAML: {path}") from exc
    if not isinstance(data, dict):
        raise GateError("exception manifest must be a mapping")
    for bad in NON_APPROVAL_KEYS:
        if bad in data:
            print(f"NOTE: ignoring '{bad}' block; only 'active' can authorise",
                  file=sys.stderr)
    active = data.get("active")
    if not isinstance(active, dict):
        # Absence of an approved block is normal; the gate then blocks everything.
        return {}
    return active


def verify_active(active: dict, image: str | None, revision: str | None,
                  now: datetime) -> list[str]:
    problems: list[str] = []
    if active.get("status") != "approved":
        problems.append(f"status is {active.get('status')!r}, not 'approved'")
    ref = active.get("owner_approval_ref")
    if not (isinstance(ref, str) and ref.strip()):
        problems.append("owner_approval_ref is empty (no owner approval)")
    if active.get("revoked") is True:
        problems.append("exception is revoked")
    if active.get("image") != image:
        problems.append(f"image {active.get('image')!r} != scanned {image!r}")
    if active.get("oci_revision") != revision:
        problems.append(
            f"oci_revision {active.get('oci_revision')!r} != scanned {revision!r}")
    expires_raw = active.get("expires")
    if not expires_raw:
        problems.append("exception has no expires field")
    else:
        try:
            exp = datetime.fromisoformat(str(expires_raw).replace("Z", "+00:00"))
        except ValueError:
            problems.append(f"expires is not ISO-8601: {expires_raw!r}")
        else:
            if exp <= now:
                problems.append(f"expired at {expires_raw} (now {now.isoformat()})")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trivy", required=True, type=Path)
    ap.add_argument("--exceptions", required=True, type=Path)
    ap.add_argument("--image", required=True,
                    help="expected image digest, sha256:<64 hex>")
    ap.add_argument("--now", help="override clock (ISO-8601) for testing")
    args = ap.parse_args()

    try:
        now = parse_now(args.now)
        image, revision, findings = load_scan(args.trivy)
        active = load_manifest(args.exceptions)
    except GateError as exc:
        print(f"FAIL (fail-closed): {exc}", file=sys.stderr)
        return 1

    if image != args.image:
        print(f"FAIL: scanned image {image!r} != expected {args.image!r}",
              file=sys.stderr)
        return 1

    blocking = len(findings)

    # A scan with no blocking findings needs no exception; the gate passes.
    if blocking == 0:
        if active:
            print("FAIL: exception exists but the scan has no blocking findings "
                  "(stale exception; reconcile and re-approve)", file=sys.stderr)
            return 1
        print("PASS: 0 blocking findings, no exception needed")
        return 0

    problems = verify_active(active, image, revision, now) if active else \
        ["no 'active' exception block present (gate blocking)"]

    if problems:
        print(f"FAIL: {blocking} blocking findings, no active exception",
              file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        for f in findings.values():
            print(f"  UNAPPROVED {f['severity']} {f['cve']} "
                  f"{f['component']}=={f['installed']}", file=sys.stderr)
        return 1

    # Active. Now reconcile manifest <-> scan, exactly.
    exempted: dict[tuple[str, str], dict] = {}
    for entry in active.get("findings") or []:
        key = (entry.get("cve"), entry.get("component"))
        if not all(key):
            print(f"FAIL: malformed exception entry {entry!r}", file=sys.stderr)
            return 1
        if key in exempted:
            print(f"FAIL: duplicate exception entry {key}", file=sys.stderr)
            return 1
        exempted[key] = entry

    failures: list[str] = []

    # 1. Every scanned blocking finding must be exempted.
    for key, f in findings.items():
        entry = exempted.get(key)
        if entry is None:
            failures.append(
                f"UNCOVERED {f['severity']} {f['cve']} {f['component']}=={f['installed']}")
            continue
        # 2. Installed version must match exactly.
        if entry.get("installed") != f["installed"]:
            failures.append(
                f"VERSION-CHANGED {f['cve']} {f['component']}: manifest "
                f"{entry.get('installed')!r} != scanned {f['installed']!r}")
        # 3. A newly available fix voids the exception for that finding.
        if f["fixed"]:
            failures.append(
                f"FIX-AVAILABLE {f['cve']} {f['component']}: fixed in {f['fixed']} "
                "-> remediate or re-review; exception no longer valid")

    # 4. Every exempted finding must still be present in the scan.
    for key in exempted:
        if key not in findings:
            failures.append(
                f"STALE-EXCEPTION {key[0]} {key[1]}: no longer a blocking finding "
                "(inventory changed; reconcile and re-approve)")

    if failures:
        print(f"FAIL: {len(failures)} reconciliation problem(s)", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1

    print(f"PASS: {blocking} blocking findings covered by active exception "
          f"({active.get('owner_approval_ref')}), expires {active.get('expires')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
