"""Exception-aware HIGH/CRITICAL gate — the enforceable blocking gate.

Design contract (fail-closed; the scanner is never downgraded to informational):

  * Every HIGH/CRITICAL finding in the Trivy report blocks unless it is covered
    by an ACTIVE exception.
  * An exception is active only when ALL of the following hold:
      - status == "approved"
      - owner_approval_ref is a non-empty string
      - revoked is not true
      - image identity matches (see identity model below)
      - oci_revision matches the scanned image's revision label
      - layer digests match, when the manifest declares them
      - expires is in the future
      - observed runtime controls match the approved baseline, when declared
  * Every scanned blocking finding must be enumerated in the exception with the
    exact (cve, package, installed_version). Coverage is NOT matched on
    (cve, package) alone.
  * An exempted finding whose FixedVersion became non-empty blocks: a published
    fix means remediate, not exempt.
  * Manifest/scan drift in either direction blocks (stale entries too).
  * Missing, unreadable, or malformed scan/manifest/controls input exits 1 with
    a reason and no traceback.

Image identity model
--------------------
Trivy reports `Metadata.ImageID`, which for `--input <tar>` is the *config*
digest, while `docker image inspect .Id` is the *image/manifest* digest. They
are different objects for the same image and must never be compared. The gate
therefore:

  1. Accepts any of: Metadata.ImageID, any Metadata.RepoDigests entry, or a
     declared manifest digest supplied via --image (repeatable).
  2. Binds content identity to the *layer* DiffIDs, which are identical across
     both views and are content-addressed. When the manifest declares
     `layer_digests`, they must match exactly.

Usage:
  python scripts/validate_security_exceptions.py \
      --trivy ovf-narration.trivy.json \
      --exceptions docs/reviews/security-exceptions.yaml \
      --image sha256:<digest> \
      [--layers layers.json] [--controls controls.json] [--now ISO8601]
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
# Keys that must never be honoured as an approval.
NON_APPROVAL_KEYS = ("proposed", "draft", "example", "template")


class GateError(Exception):
    """Any input problem that must fail the gate closed."""


def parse_now(value: str | None) -> datetime:
    if value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise GateError(f"--now is not ISO-8601: {value!r}") from exc
    return datetime.now(timezone.utc)


def _read_json(path: Path, what: str) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GateError(f"{what} not found: {path}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise GateError(f"{what} is not valid JSON: {path}") from exc


def load_scan(path: Path) -> dict:
    data = _read_json(path, "vulnerability scan")
    if not isinstance(data, dict) or "Results" not in data:
        raise GateError(f"vulnerability scan has no Results section: {path}")
    meta = data.get("Metadata")
    if not isinstance(meta, dict) or not meta.get("ImageID"):
        raise GateError("vulnerability scan has no Metadata.ImageID "
                        "(was the image actually scanned?)")
    labels = ((meta.get("ImageConfig") or {}).get("config") or {}).get("Labels") or {}
    findings: dict[tuple[str, str], dict] = {}
    for result in data.get("Results") or []:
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
    return {
        "image_id": meta.get("ImageID"),
        "repo_digests": list(meta.get("RepoDigests") or []),
        "revision": labels.get("org.opencontainers.image.revision"),
        "diff_ids": list((meta.get("ImageConfig") or {})
                         .get("RootFS", {}).get("Layers") or []),
        "findings": findings,
    }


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
    return active if isinstance(active, dict) else {}


def verify_active(active: dict, scan: dict, expected_images: set[str],
                  expected_revision: str | None, now: datetime,
                  observed_diff_ids: list[str] | None = None) -> list[str]:
    problems: list[str] = []

    if active.get("status") != "approved":
        problems.append(f"status is {active.get('status')!r}, not 'approved'")
    ref = active.get("owner_approval_ref")
    if not (isinstance(ref, str) and ref.strip()):
        problems.append("owner_approval_ref is empty (no owner approval)")
    if active.get("revoked") is True:
        problems.append("exception is revoked")

    # --- image identity -----------------------------------------------------
    # The manifest must name the scanned image itself. `--image` is an
    # ASSERTION about which image was scanned, not an alternative identity: if
    # it disagrees with the scan, the scan is of the wrong image and CI must
    # fail regardless of what the manifest says.
    scanned_ids = {scan["image_id"], *scan["repo_digests"]}
    if expected_images and not (expected_images & scanned_ids):
        problems.append("the scan is of a different image than --image claims "
                        f"(scanned: {sorted(scanned_ids)}, "
                        f"claimed: {sorted(expected_images)})")
    declared = active.get("image")
    if not declared:
        problems.append("exception has no image field")
    elif declared not in scanned_ids:
        problems.append(f"image {declared!r} is not the scanned image "
                        f"(observed: {sorted(scanned_ids)})")

    # --- OCI revision -------------------------------------------------------
    want_rev = expected_revision or active.get("oci_revision")
    if not want_rev:
        problems.append("no expected oci_revision (manifest and --oci-revision "
                        "both absent)")
    elif active.get("oci_revision") != scan["revision"]:
        problems.append(f"oci_revision {active.get('oci_revision')!r} != "
                        f"scanned {scan['revision']!r}")
    elif want_rev != scan["revision"]:
        problems.append(f"expected oci_revision {want_rev!r} != "
                        f"scanned {scan['revision']!r}")

    # --- layer content identity ------------------------------------------
    # Trivy does not emit layer DiffIDs, so the observed set comes from the
    # separately generated layers file (--layers), captured before any override.
    # A manifest that pins layer_digests must agree with that observed set.
    declared_layers = active.get("layer_digests")
    if declared_layers is not None and observed_diff_ids:
        if list(declared_layers) != list(observed_diff_ids):
            problems.append("layer_digests do not match the scanned image "
                            "(content changed under the same tag)")

    # --- expiry -------------------------------------------------------------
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


def verify_controls(active: dict, controls_path: Path | None) -> list[str]:
    """Compare observed runtime controls to the approved baseline."""
    baseline = active.get("controls")
    if not baseline:
        return []
    if controls_path is None:
        return ["exception declares controls but --controls was not supplied "
                "(cannot prove the controls still hold)"]
    observed = _read_json(controls_path, "controls report")
    problems: list[str] = []
    for key, want in baseline.items():
        if key not in observed:
            problems.append(f"control {key!r} missing from the controls report")
            continue
        got = observed[key]
        if isinstance(want, list):
            if list(got) != list(want):
                problems.append(f"control {key!r} changed: {got!r} != {want!r}")
        elif str(got) != str(want):
            problems.append(f"control {key!r} changed: {got!r} != {want!r}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trivy", required=True, type=Path)
    ap.add_argument("--exceptions", required=True, type=Path)
    ap.add_argument("--image", action="append", default=[],
                    help="expected image digest (repeatable)")
    ap.add_argument("--oci-revision", help="expected OCI revision label")
    ap.add_argument("--layers", type=Path,
                    help="JSON array of expected layer diff_ids")
    ap.add_argument("--controls", type=Path,
                    help="JSON of observed runtime controls")
    ap.add_argument("--now", help="override clock (ISO-8601) for testing")
    args = ap.parse_args()

    try:
        now = parse_now(args.now)
        scan = load_scan(args.trivy)
        active = load_manifest(args.exceptions)
        # The authoritative observed layer set: the separately generated layers
        # file when supplied, otherwise whatever the scan itself reported. This
        # must be captured BEFORE any override so the manifest is compared
        # against the real observed content, not against the override itself.
        observed_layers = list(scan["diff_ids"])
        if args.layers is not None:
            layers = _read_json(args.layers, "layers file")
            if not isinstance(layers, list):
                raise GateError("layers file must be a JSON array")
            if not layers:
                raise GateError("layers file is empty")
            if observed_layers and list(layers) != observed_layers:
                print("FAIL: scanned layers differ from the expected layers "
                      "(the tag was rebuilt under the same name)", file=sys.stderr)
                return 1
            observed_layers = list(layers)
        elif not observed_layers:
            raise GateError("no layer identity available: pass --layers so the "
                            "image content can be bound")
    except GateError as exc:
        print(f"FAIL (fail-closed): {exc}", file=sys.stderr)
        return 1

    findings = scan["findings"]
    blocking = len(findings)

    # A clean scan needs no exception, but a lingering exception is stale.
    if blocking == 0:
        if active:
            print("FAIL: exception exists but the scan has no blocking findings "
                  "(stale exception; reconcile and re-approve)", file=sys.stderr)
            return 1
        print("PASS: 0 blocking findings, no exception needed")
        return 0

    problems = verify_active(active, scan, set(args.image),
                             args.oci_revision, now,
                             observed_diff_ids=observed_layers) if active else \
        ["no 'active' exception block present (gate blocking)"]

    if problems:
        print(f"FAIL: {blocking} blocking findings, no active exception",
              file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        for f in sorted(findings.values(), key=lambda x: (x["cve"], x["component"])):
            print(f"  UNAPPROVED {f['severity']} {f['cve']} "
                  f"{f['component']}=={f['installed']}", file=sys.stderr)
        return 1

    # Active. Reconcile manifest <-> scan exactly.
    exempted: dict[tuple[str, str], dict] = {}
    for entry in active.get("findings") or []:
        if not isinstance(entry, dict):
            print(f"FAIL: malformed exception entry {entry!r}", file=sys.stderr)
            return 1
        key = (entry.get("cve"), entry.get("component"))
        if not all(key):
            print(f"FAIL: malformed exception entry {entry!r}", file=sys.stderr)
            return 1
        if key in exempted:
            print(f"FAIL: duplicate exception entry {key}", file=sys.stderr)
            return 1
        exempted[key] = entry

    failures: list[str] = []

    for key, f in findings.items():
        entry = exempted.get(key)
        if entry is None:
            failures.append(f"UNCOVERED {f['severity']} {f['cve']} "
                            f"{f['component']}=={f['installed']}")
            continue
        if entry.get("installed") != f["installed"]:
            failures.append(
                f"VERSION-CHANGED {f['cve']} {f['component']}: manifest "
                f"{entry.get('installed')!r} != scanned {f['installed']!r}")
        if f["fixed"]:
            failures.append(
                f"FIX-AVAILABLE {f['cve']} {f['component']}: fixed in {f['fixed']} "
                "-> remediate or re-review; the exception no longer applies")

    for key in exempted:
        if key not in findings:
            failures.append(
                f"STALE-EXCEPTION {key[0]} {key[1]}: no longer a blocking finding "
                "(inventory changed; reconcile and re-approve)")

    try:
        failures.extend(verify_controls(active, args.controls))
    except GateError as exc:
        print(f"FAIL (fail-closed): {exc}", file=sys.stderr)
        return 1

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
