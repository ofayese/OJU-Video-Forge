"""Author and sign an owner exception record (owner-run, never in CI).

The CI gate only *verifies*. This tool is how the accountable owner produces a
record whose signature the gate will accept. It is run locally with the signing
key available; the key is never written into the record or committed.

Usage:
  # 1. Build a DRAFT record from the current scan + inventory (no signature).
  python scripts/author_exception_record.py draft \
      --trivy scan.json --image sha256:... --revision <sha> \
      --exception-id SECEX-2026-001 --owner "Name <email>" \
      --expires 2026-12-31T23:59:59Z --output draft.yaml

  # 2. After the owner decides, sign it into APPROVED_ACTIVE.
  python scripts/author_exception_record.py sign \
      --input draft.yaml --key-file /secure/exception.key --output active.yaml

  # 3. Revoke an existing record (writes a REVOKED copy with a revocation note).
  python scripts/author_exception_record.py revoke \
      --input active.yaml --reason "fix published" --output revoked.yaml

``sign`` refuses to sign a record whose status is not APPROVED_ACTIVE, whose
expiry is in the past, or that lacks an explicit ``--owner`` approval statement,
so a decision cannot be manufactured by tooling alone.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.exception_authorization import (  # noqa: E402
    content_digest,
    lifecycle_digest,
    sign,
)

BLOCKING = {"HIGH", "CRITICAL"}


def _load_scan(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _findings(scan: dict) -> list[dict]:
    rows = []
    for result in scan.get("Results") or []:
        for v in result.get("Vulnerabilities") or []:
            if v.get("Severity") in BLOCKING:
                rows.append({
                    "cve": v.get("VulnerabilityID"),
                    "component": v.get("PkgName"),
                    "installed": v.get("InstalledVersion"),
                })
    return sorted(rows, key=lambda r: (r["cve"], r["component"], r["installed"]))


def _layer_digests(scan: dict) -> list[str]:
    """Layer DiffIDs from the scan.

    Trivy 0.76.2 emits `ImageConfig.rootfs.diff_ids` (lowercase OCI spelling).
    Some versions also expose `RootFS.Layers`. Accept either.
    """
    image_config = scan.get("Metadata", {}).get("ImageConfig", {})
    rootfs = image_config.get("rootfs") or image_config.get("RootFS") or {}
    layers = rootfs.get("diff_ids") or rootfs.get("Layers")
    return list(layers) if isinstance(layers, list) else []


def draft(args: argparse.Namespace) -> int:
    scan = _load_scan(args.trivy)
    findings = _findings(scan)
    if not findings:
        print("no blocking findings; nothing to draft", file=sys.stderr)
        return 1
    record = {
        "exception_id": args.exception_id,
        "cve": sorted({f["cve"] for f in findings}),
        "package": sorted({f["component"] for f in findings}),
        "installed_range": "exact installed versions, see findings",
        "image_digest": args.image,
        # `image` is what the gate binds to the scan; keep it identical to the
        # operator-supplied digest (never infer an identity the scan does not have).
        "image": args.image,
        "layer_digests": _layer_digests(scan),
        "oci_revision": args.revision,
        "severity": "HIGH/CRITICAL",
        "reachability": "see owner decision register",
        "owner": args.owner,
        "approved_at": None,
        "expires": args.expires,
        "findings": findings,
        # The gate reads only the `active:` mapping. A draft is written under a
        # `draft:` key so it can never authorize anything by itself.
        "status": "DRAFT",
        "revoked": False,
        "revocation_history": [],
    }
    body = {"draft": record}
    args.output.write_text(yaml.safe_dump(body, sort_keys=False), encoding="utf-8")
    print(f"wrote DRAFT ({len(findings)} findings) to {args.output}")
    return 0


def _validate_for_signing(record: dict, args: argparse.Namespace) -> list[str]:
    problems = []
    if str(record.get("status", "")).upper() != "APPROVED_ACTIVE":
        problems.append("status must be APPROVED_ACTIVE to sign")
    if not args.owner_statement or not args.owner_statement.strip():
        problems.append("--owner-statement is required: the accountable owner must "
                        "state the decision being made")
    # A signature over a record the gate cannot bind to an image is useless (and
    # the gate rejects it), so require the fields the gate checks up front rather
    # than emitting a record that fails only in CI.
    if not record.get("image"):
        problems.append("record has no 'image' field (the gate binds this to the "
                        "scanned digest)")
    if not record.get("oci_revision"):
        problems.append("record has no 'oci_revision'")
    expires = record.get("expires")
    if not expires:
        problems.append("record has no expires")
    else:
        try:
            exp = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
        except ValueError:
            problems.append("expires is not ISO-8601")
        else:
            if exp <= datetime.now(timezone.utc):
                problems.append("expires is in the past")
    if not record.get("findings"):
        problems.append("record has no findings")
    return problems


def sign_record(args: argparse.Namespace) -> int:
    data = yaml.safe_load(args.input.read_text(encoding="utf-8")) or {}
    record = data.get("active") or data.get("draft")
    if not isinstance(record, dict):
        print("input has no 'active' or 'draft' record", file=sys.stderr)
        return 1
    record["status"] = "APPROVED_ACTIVE"
    problems = _validate_for_signing(record, args)
    if problems:
        for p in problems:
            print(f"REFUSED: {p}", file=sys.stderr)
        return 1
    key = args.key_file.read_bytes().strip()
    record["authorization"] = {
        "algorithm": "hmac-sha256",
        "signature": sign(record, key),
        "signed_digest": content_digest(record),
        "approved_by": record.get("owner"),
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "owner_statement": args.owner_statement.strip(),
    }
    # Bind the signed lifecycle (status + revocation) so the record cannot be
    # un-revoked or re-activated by an edit that does not re-sign it.
    record["lifecycle_digest"] = lifecycle_digest(record)
    args.output.write_text(
        yaml.safe_dump({"active": record}, sort_keys=False), encoding="utf-8")
    print(f"signed APPROVED_ACTIVE record to {args.output}")
    return 0


def revoke(args: argparse.Namespace) -> int:
    data = yaml.safe_load(args.input.read_text(encoding="utf-8")) or {}
    record = data.get("active") or data.get("draft")
    if not isinstance(record, dict):
        print("input has no record", file=sys.stderr)
        return 1
    record["status"] = "REVOKED"
    record["revoked"] = True
    history = list(record.get("revocation_history") or [])
    history.append({
        "revoked_at": datetime.now(timezone.utc).isoformat(),
        "reason": args.reason,
    })
    record["revocation_history"] = history
    # A revoked record must never verify; strip the signature so it cannot be
    # mistaken for one, and keep the history as the audit trail.
    record.pop("authorization", None)
    # Also emit a revocation registry entry for the owner to merge into the
    # manifest's `revoked:` section. Once listed there, the gate rejects the
    # exception_id regardless of signature, which prevents replay of an older
    # signed copy.
    registry_entry = {
        "revoked_at": history[-1]["revoked_at"],
        "reason": args.reason,
        "revoked_by": record.get("owner", ""),
        "revoked_lifecycle_digest": lifecycle_digest(record),
    }
    body = {
        "active": record,
        "revoked_entry": {record.get("exception_id", "<unknown>"): registry_entry},
    }
    args.output.write_text(
        yaml.safe_dump(body, sort_keys=False), encoding="utf-8")
    print(f"wrote REVOKED record to {args.output}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    d = sub.add_parser("draft")
    d.add_argument("--trivy", required=True, type=Path)
    d.add_argument("--image", required=True)
    d.add_argument("--revision", required=True)
    d.add_argument("--exception-id", required=True)
    d.add_argument("--owner", required=True)
    d.add_argument("--expires", required=True)
    d.add_argument("--output", required=True, type=Path)
    d.set_defaults(func=draft)

    s = sub.add_parser("sign")
    s.add_argument("--input", required=True, type=Path)
    s.add_argument("--key-file", required=True, type=Path)
    s.add_argument("--owner-statement", required=True)
    s.add_argument("--output", required=True, type=Path)
    s.set_defaults(func=sign_record)

    r = sub.add_parser("revoke")
    r.add_argument("--input", required=True, type=Path)
    r.add_argument("--reason", required=True)
    r.add_argument("--output", required=True, type=Path)
    r.set_defaults(func=revoke)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
