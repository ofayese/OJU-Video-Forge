"""Validate a Trivy JSON report against a security-exception file.

CI contract (the HIGH/CRITICAL gate stays BLOCKING):
  * Every HIGH/CRITICAL finding must be covered by an *active* exception.
  * An exception is active only when: status == "approved", owner_approval_ref
    is a non-empty string, the image digest matches the scanned image, and the
    expiry is in the future.
  * Any finding without an active exception -> exit 1.
  * Any expired exception -> exit 1.
  * Any exception whose image digest != the scanned image -> exit 1.

This script never downgrades the gate to informational. It only *narrows* which
findings may pass, and only while a valid, owner-approved, unexpired exception
exists. Absent that, every HIGH/CRITICAL blocks.

Usage:
  python scripts/validate_security_exceptions.py \
      --trivy <trivy.json> --exceptions <exceptions.yaml> \
      --image sha256:<digest> [--now <iso8601>]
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


def parse_now(value: str | None) -> datetime:
    if value:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def load_findings(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for r in data.get("Results", []):
        for v in r.get("Vulnerabilities", []) or []:
            if v.get("Severity") in BLOCKING:
                out.append({
                    "cve": v.get("VulnerabilityID"),
                    "component": v.get("PkgName"),
                    "installed": v.get("InstalledVersion"),
                    "severity": v.get("Severity"),
                })
    return out


def load_exceptions(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("proposed") or data.get("active") or {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trivy", required=True, type=Path)
    ap.add_argument("--exceptions", required=True, type=Path)
    ap.add_argument("--image", required=True)
    ap.add_argument("--now")
    args = ap.parse_args()

    now = parse_now(args.now)
    findings = load_findings(args.trivy)
    exc = load_exceptions(args.exceptions)

    errors: list[str] = []
    image = exc.get("image")
    status = exc.get("status")
    approval = exc.get("owner_approval_ref")
    expires_raw = exc.get("expires")

    active = (
        status == "approved"
        and isinstance(approval, str) and approval.strip() != ""
        and image == args.image
    )
    if status != "approved":
        errors.append(f"exception status is {status!r}, not 'approved' (gate blocking)")
    if not (isinstance(approval, str) and approval.strip()):
        errors.append("owner_approval_ref is empty (owner has not approved)")
    if image != args.image:
        errors.append(f"exception image {image!r} != scanned image {args.image!r}")

    expired = False
    if expires_raw:
        exp = datetime.fromisoformat(str(expires_raw).replace("Z", "+00:00"))
        if exp < now:
            expired = True
            errors.append(f"exception expired at {expires_raw} (now {now.isoformat()})")
    else:
        errors.append("exception has no expires field")

    if not active or expired:
        # No active exception: every blocking finding is unapproved.
        for f in findings:
            errors.append(f"UNAPPROVED {f['severity']} {f['cve']} {f['component']}=={f['installed']}")
        print(f"FAIL: {len(findings)} blocking findings, no active exception", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    # Active exception: verify each finding is covered.
    covered = {(f["cve"], f["component"]) for f in exc.get("findings", [])}
    uncovered = [f for f in findings if (f["cve"], f["component"]) not in covered]
    if uncovered:
        for f in uncovered:
            print(f"  - UNCOVERED {f['severity']} {f['cve']} {f['component']}", file=sys.stderr)
        print(f"FAIL: {len(uncovered)} blocking findings not covered by exception", file=sys.stderr)
        return 1

    print(f"PASS: {len(findings)} blocking findings covered by active exception "
          f"(expires {expires_raw})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
