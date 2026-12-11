#!/usr/bin/env python3
"""OJU Video Forge — Licensing Compliance Validator.

Advisory and release-gate validation of the licensing proposal documents
in docs/licensing-proposal/.  Read-only: does not activate any license,
does not modify distribution authorization, and does not fail existing
security CI because of pending owner decisions.

Two modes:

  * --advisory  (default)  Read-only gap report.  Exits 0 even when gaps
    are found; suitable for local development and review.
  * --release-gate         Fails closed for missing mandatory license
    evidence.  Enforcement is activated only by a verified, independently
    signed owner approval record (--owner-approval-record plus
    --owner-signing-key-file) bound to the license scope, distribution
    target, and repository revision.  A bare --owner-authorized flag is no
    longer accepted as authorization.  Not wired into any deployment or
    public-release workflow.

SPDX license identifiers are used where applicable.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts import license_authorization as license_auth  # noqa: E402

LICENSING_DIR = ROOT / "docs" / "licensing-proposal"

SCOPE_YAML = LICENSING_DIR / "LICENSE-SCOPE.draft.yaml"
INVENTORY_CSV = LICENSING_DIR / "LICENSE-INVENTORY.csv"
THIRD_PARTY_NOTICES = LICENSING_DIR / "THIRD-PARTY-NOTICES.draft.md"
MODEL_LICENSES = LICENSING_DIR / "MODEL-LICENSES.draft.md"
OWNER_DECISION_PACKAGE = LICENSING_DIR / "OWNER-DECISION-PACKAGE.md"

# SPDX identifiers recognised by this validator.  Anything not in this set
# is flagged as "unknown" in advisory mode and as a hard error in
# release-gate mode.
KNOWN_SPDX = {
    "Apache-2.0",
    "MIT",
    "BSD-3-Clause",
    "GPL-2.0-only",
    "GPL-2.0-or-later",
    "GPL-3.0-only",
    "GPL-3.0-or-later",
    "LGPL-2.1-only",
    "LGPL-2.1-or-later",
    "FTL",
    "Zlib",
    "PSF-2.0",
    "ISC",
    "Apache-2.0 WITH LLVM-exception",
    "N/A",
}

# Licences that are copyleft and require legal review before distribution.
COPYLEFT_SPDX = {
    "GPL-2.0-only",
    "GPL-2.0-or-later",
    "GPL-3.0-only",
    "GPL-3.0-or-later",
    "LGPL-2.1-only",
    "LGPL-2.1-or-later",
}

# Paths that are deliberately excluded from licence classification.
EXCLUDED_SCOPES = {"excluded"}

# Result container.
class Finding:
    __slots__ = ("severity", "code", "message", "path", "detail")

    def __init__(self, severity: str, code: str, message: str,
                 path: str | None = None, detail: str | None = None) -> None:
        self.severity = severity  # "error", "warning", "info"
        self.code = code
        self.message = message
        self.path = path
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "detail": self.detail,
        }


# ---------------------------------------------------------------------------
# Inventory helpers
# ---------------------------------------------------------------------------

def _display_path(path: Path | str) -> str:
    """Display a path, relative to ROOT when possible."""
    p = Path(path)
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def tracked_files() -> list[Path]:
    """Return all files tracked by git (the inventory of actual source files)."""
    result = subprocess.run(
        ["git", "ls-files", "--full-name"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return []
    return [ROOT / line for line in result.stdout.splitlines() if line.strip()]


def _glob_match(pattern: str, rel: str) -> bool:
    """Match a path string against a glob pattern (supports **)."""
    return fnmatch.fnmatch(rel, pattern)


# ---------------------------------------------------------------------------
# Scope YAML loading
# ---------------------------------------------------------------------------

def load_scope() -> tuple[list[dict[str, Any]], list[Finding]]:
    """Load and validate LICENSE-SCOPE.draft.yaml."""
    findings: list[Finding] = []
    if not SCOPE_YAML.exists():
        findings.append(Finding("error", "SCOPE-MISSING",
                                f"{_display_path(SCOPE_YAML)} not found"))
        return [], findings
    try:
        doc = yaml.safe_load(SCOPE_YAML.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        findings.append(Finding("error", "SCOPE-YAML-INVALID",
                                f"{_display_path(SCOPE_YAML)} is not valid YAML: {exc}"))
        return [], findings
    if not isinstance(doc, dict) or "license_scope" not in doc:
        findings.append(Finding("error", "SCOPE-SCHEMA",
                                f"{_display_path(SCOPE_YAML)} missing 'license_scope' mapping"))
        return [], findings
    entries = doc["license_scope"]
    if not isinstance(entries, list):
        findings.append(Finding("error", "SCOPE-SCHEMA",
                                "'license_scope' must be a list of entries"))
        return [], findings
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            findings.append(Finding("error", "SCOPE-ENTRY-SCHEMA",
                                    f"entry {i} is not a mapping", path=str(SCOPE_YAML)))
            continue
        for key in ("path", "license", "scope"):
            if key not in entry:
                findings.append(Finding("error", "SCOPE-ENTRY-KEY",
                                        f"entry {i} missing required key '{key}'", path=str(SCOPE_YAML)))
        lic = entry.get("license")
        if lic is not None and lic not in KNOWN_SPDX and not lic.startswith("("):
            findings.append(Finding("warning", "SCOPE-LICENSE-UNKNOWN",
                                    f"entry {i} license '{lic}' is not a recognised SPDX identifier",
                                    path=str(SCOPE_YAML)))
    return entries, findings


# ---------------------------------------------------------------------------
# Path classification
# ---------------------------------------------------------------------------

def classify_path(rel: str, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return all scope entries whose path pattern matches `rel`."""
    matches: list[dict[str, Any]] = []
    for entry in entries:
        pattern = entry.get("path", "")
        if _glob_match(pattern, rel):
            matches.append(entry)
    return matches


def check_conflicting_classifications(entries: list[dict[str, Any]],
                                      files: list[Path]) -> list[Finding]:
    """Detect files matched by multiple scope entries with different licences."""
    findings: list[Finding] = []
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        matches = classify_path(rel, entries)
        if len(matches) > 1:
            licences = {m.get("license") for m in matches}
            if len(licences) > 1:
                findings.append(Finding(
                    "warning", "PATH-CONFLICT",
                    f"{rel} matched by {len(matches)} scope entries with "
                    f"different licences: {sorted(licences)}",
                    path=rel,
                    detail=f"entries: {[m.get('path') for m in matches]}"))
    return findings


def check_unclassified_files(entries: list[dict[str, Any]],
                             files: list[Path]) -> list[Finding]:
    """Detect tracked source files not covered by any scope entry."""
    findings: list[Finding] = []
    # Paths that are legitimately unclassified (config, hidden, etc.)
    skip_prefixes = (".git/", ".github/", "docs/licensing-proposal/")
    skip_extensions = {".md", ".txt", ".csv", ".yaml", ".yml", ".json", ".lock",
                       ".png", ".jpg", ".svg", ".ico", ".wav", ".mp4", ".tar"}
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(skip_prefixes):
            continue
        if path.suffix.lower() in skip_extensions:
            continue
        if not classify_path(rel, entries):
            findings.append(Finding(
                "warning", "FILE-UNCLASSIFIED",
                f"{rel} is not covered by any licence-scope entry",
                path=rel))
    return findings


# ---------------------------------------------------------------------------
# Dependency manifest cross-check
# ---------------------------------------------------------------------------

def _parse_requirements(path: Path) -> list[dict[str, str]]:
    """Parse a requirements.lock.txt-style file into package entries."""
    packages: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "==" in stripped:
            name, _, version = stripped.partition("==")
            packages.append({"name": name.strip(), "version": version.strip()})
        elif current:
            # continuation / dependency comment lines carry no package info
            pass
    return packages


def load_dependency_manifests() -> dict[str, list[dict[str, str]]]:
    """Load all Python requirements lockfiles and the frontend lockfile."""
    manifests: dict[str, list[dict[str, str]]] = {}
    for pattern in ("requirements*.txt",):
        for path in sorted(ROOT.glob(pattern)):
            manifests[str(path.relative_to(ROOT))] = _parse_requirements(path)
    pkg_lock = ROOT / "frontend" / "package-lock.json"
    if pkg_lock.exists():
        try:
            doc = json.loads(pkg_lock.read_text(encoding="utf-8"))
            packages = doc.get("packages", {})
            frontend_pkgs: list[dict[str, str]] = []
            for key, value in packages.items():
                if not key or key == "":
                    continue
                name = key.split("/")[-1] if "/" in key else key
                version = value.get("version", "") if isinstance(value, dict) else ""
                frontend_pkgs.append({"name": name, "version": version})
            manifests["frontend/package-lock.json"] = frontend_pkgs
        except (json.JSONDecodeError, OSError):
            pass
    return manifests


def _parse_third_party_table(text: str) -> list[dict[str, str]]:
    """Parse the markdown package table from THIRD-PARTY-NOTICES.draft.md."""
    packages: list[dict[str, str]] = []
    in_table = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and "Package" in stripped and "Version" in stripped:
            in_table = True
            continue
        if in_table:
            if stripped.startswith("|") and "---" in stripped:
                continue
            if stripped.startswith("|"):
                cells = [c.strip() for c in stripped.strip("|").split("|")]
                if len(cells) >= 3 and cells[0] and cells[0] != "Package":
                    packages.append({
                        "package": cells[0],
                        "version": cells[1],
                        "license": cells[2],
                    })
            else:
                in_table = False
    return packages


def cross_check_notices(manifests: dict[str, list[dict[str, str]]],
                        findings: list[Finding]) -> None:
    """Cross-check THIRD-PARTY-NOTICES against dependency manifests."""
    if not THIRD_PARTY_NOTICES.exists():
        findings.append(Finding("error", "NOTICES-MISSING",
                                f"{_display_path(THIRD_PARTY_NOTICES)} not found"))
        return
    text = THIRD_PARTY_NOTICES.read_text(encoding="utf-8", errors="replace")
    noticed = _parse_third_party_table(text)
    all_manifest_pkgs: dict[str, str] = {}
    for _source, pkgs in manifests.items():
        for p in pkgs:
            all_manifest_pkgs[p["name"].lower()] = p["version"]
    for entry in noticed:
        name = entry["package"].lower()
        if name not in all_manifest_pkgs:
            findings.append(Finding(
                "warning", "NOTICE-NOT-IN-MANIFEST",
                f"package '{entry['package']}' in THIRD-PARTY-NOTICES not found in any lockfile",
                path=_display_path(THIRD_PARTY_NOTICES),
                detail=f"version={entry['version']} license={entry['license']}"))
    # Also report lockfile packages missing from notices (advisory only).
    noticed_names = {e["package"].lower() for e in noticed}
    for name, version in all_manifest_pkgs.items():
        if name not in noticed_names:
            findings.append(Finding(
                "info", "MANIFEST-NOT-IN-NOTICES",
                f"lockfile package '{name}' {version} not listed in THIRD-PARTY-NOTICES",
                detail="add to notices before release"))


# ---------------------------------------------------------------------------
# Model licence verification
# ---------------------------------------------------------------------------

def _parse_model_table(text: str) -> list[dict[str, str]]:
    """Parse the markdown model table from MODEL-LICENSES.draft.md."""
    models: list[dict[str, str]] = []
    in_table = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and "Model" in stripped and "License" in stripped:
            in_table = True
            continue
        if in_table:
            if stripped.startswith("|") and "---" in stripped:
                continue
            if stripped.startswith("|"):
                cells = [c.strip() for c in stripped.strip("|").split("|")]
                if len(cells) >= 9 and cells[0] and cells[0] != "Model":
                    models.append({
                        "model": cells[0],
                        "publisher": cells[1],
                        "repository": cells[2],
                        "revision": cells[3],
                        "sha256": cells[4],
                        "license": cells[5],
                        "commercial": cells[6],
                        "redistribution": cells[7],
                        "fine_tuning": cells[8],
                        "status": cells[9] if len(cells) > 9 else "",
                    })
            else:
                in_table = False
    return models


def verify_models(findings: list[Finding]) -> None:
    """Verify model identities and artifact hashes from MODEL-LICENSES.draft.md."""
    if not MODEL_LICENSES.exists():
        findings.append(Finding("error", "MODELS-MISSING",
                                f"{_display_path(MODEL_LICENSES)} not found"))
        return
    text = MODEL_LICENSES.read_text(encoding="utf-8", errors="replace")
    models = _parse_model_table(text)
    for m in models:
        lic = m["license"]
        if lic not in KNOWN_SPDX and lic != "(unknown)" and lic != "Unknown":
            findings.append(Finding(
                "warning", "MODEL-LICENSE-UNKNOWN",
                f"model '{m['model']}' license '{lic}' is not a recognised SPDX identifier",
                path=_display_path(MODEL_LICENSES),
                detail=f"license={lic}")),
        sha = m["sha256"]
        if sha and sha != "(unknown)" and sha != "(per artifact)" and sha != "(varies)":
            if not re.fullmatch(r"[0-9a-f]{64}", sha):
                findings.append(Finding(
                    "warning", "MODEL-SHA-INVALID",
                    f"model '{m['model']}' SHA-256 '{sha}' is not a valid 64-hex digest",
                path=_display_path(MODEL_LICENSES),
                detail=f"license={lic}")),
        # Bundled vs externally supplied detection
        bundled_models_dir = ROOT / "models"
        if bundled_models_dir.exists():
            for model_dir in bundled_models_dir.iterdir():
                if model_dir.is_dir():
                    findings.append(Finding(
                        "info", "MODEL-BUNDLED",
                        f"bundled model directory present: models/{model_dir.name}",
                        detail="confirm licence coverage in MODEL-LICENSES.draft.md"))


# ---------------------------------------------------------------------------
# Copyright notices
# ---------------------------------------------------------------------------

def report_copyright_notices(findings: list[Finding]) -> None:
    """Report files that carry copyright notices (for NOTICE generation)."""
    notice_re = re.compile(r"(?i)copyright\s+(?:©\s*)?\d{4}(?:[-,]\s*\d{4})?\s+[^\n]")
    for path in tracked_files():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeDecodeError):
            continue
        for match in notice_re.finditer(text):
            findings.append(Finding(
                "info", "COPYRIGHT-NOTICE",
                "copyright notice found",
                path=str(path.relative_to(ROOT)),
                detail=match.group(0)[:120]))


# ---------------------------------------------------------------------------
# Missing evidence
# ---------------------------------------------------------------------------

def detect_missing_evidence(entries: list[dict[str, Any]],
                            files: list[Path],
                            findings: list[Finding]) -> None:
    """Identify community-scope files lacking licence evidence."""
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        matches = classify_path(rel, entries)
        for m in matches:
            scope = m.get("scope", "")
            lic = m.get("license", "")
            if scope == "community" and lic == "Apache-2.0":
                # Community Apache-2.0 files should have a copyright header.
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except (OSError, UnicodeDecodeError):
                    continue
                if path.suffix.lower() in {".py", ".ts", ".tsx", ".js", ".jsx"}:
                    if not re.search(r"(?i)copyright", text):
                        findings.append(Finding(
                            "info", "MISSING-COPYRIGHT-HEADER",
                            f"{rel} is community Apache-2.0 but has no copyright header",
                            path=rel))


# ---------------------------------------------------------------------------
# Proprietary modules in community paths
# ---------------------------------------------------------------------------

def detect_proprietary_in_community(entries: list[dict[str, Any]],
                                    files: list[Path],
                                    findings: list[Finding]) -> None:
    """Detect proposed proprietary modules referenced from community paths."""
    commercial_indicators = ("commercial/", "enterprise/", "proprietary/")
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if any(ind in rel for ind in commercial_indicators):
            continue
        matches = classify_path(rel, entries)
        for m in matches:
            if m.get("scope") == "community":
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except (OSError, UnicodeDecodeError):
                    continue
                if "commercial" in text.lower() and ("proprietary" in text.lower()
                                                      or "commercial edition" in text.lower()):
                    findings.append(Finding(
                        "info", "PROPRIETARY-REFERENCE",
                        f"{rel} references commercial/proprietary modules while classified community",
                        path=rel))


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

def _render_human(findings: list[Finding]) -> str:
    lines: list[str] = []
    if not findings:
        lines.append("No licensing findings.")
        return "\n".join(lines)
    by_severity: dict[str, list[Finding]] = {}
    for f in findings:
        by_severity.setdefault(f.severity, []).append(f)
    for sev in ("error", "warning", "info"):
        for f in by_severity.get(sev, []):
            parts = [f"[{sev.upper()}] {f.code}"]
            if f.path:
                parts.append(f"path={f.path}")
            parts.append(f.message)
            if f.detail:
                parts.append(f"detail={f.detail}")
            lines.append(" | ".join(parts))
    return "\n".join(lines)


def _render_json(findings: list[Finding]) -> str:
    return json.dumps([f.to_dict() for f in findings], indent=2)


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------

def run_advisory(entries: list[dict[str, Any]],
                 files: list[Path],
                 manifests: dict[str, list[dict[str, str]]],
                 findings: list[Finding]) -> None:
    """Advisory mode: read-only gap report, never fails."""
    findings.extend(check_conflicting_classifications(entries, files))
    findings.extend(check_unclassified_files(entries, files))
    cross_check_notices(manifests, findings)
    verify_models(findings)
    report_copyright_notices(findings)
    detect_missing_evidence(entries, files, findings)
    detect_proprietary_in_community(entries, files, findings)


def run_release_gate(entries: list[dict[str, Any]],
                     files: list[Path],
                     manifests: dict[str, list[dict[str, str]]],
                     findings: list[Finding],
                     target: str,
                     owner_authorized: bool) -> None:
    """Release-gate mode: fails closed for missing mandatory evidence.

    ``owner_authorized`` is True only when the caller (the CLI) has presented
    a verified, independently signed owner approval record. The gate itself
    never treats a command-line flag as authorization.
    """
    if not owner_authorized:
        findings.append(Finding(
            "error", "RELEASE-GATE-NOT-AUTHORIZED",
            "release-gate enforcement requires --owner-authorized; "
            "no licence activation is implied"))
    # Evaluate only the selected distribution target.
    if target not in ("community", "commercial"):
        findings.append(Finding(
            "error", "RELEASE-GATE-INVALID-TARGET",
            f"invalid distribution target '{target}'; use 'community' or 'commercial'"))
        return
    findings.extend(check_conflicting_classifications(entries, files))
    findings.extend(check_unclassified_files(entries, files))
    cross_check_notices(manifests, findings)
    verify_models(findings)
    report_copyright_notices(findings)
    detect_missing_evidence(entries, files, findings)
    detect_proprietary_in_community(entries, files, findings)
    # Copyleft components in community scope require legal review.
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        matches = classify_path(rel, entries)
        for m in matches:
            lic = m.get("license", "")
            scope = m.get("scope", "")
            if target == "community" and scope == "community" and lic in COPYLEFT_SPDX:
                findings.append(Finding(
                    "error", "RELEASE-GATE-COPYLEFT",
                    f"{rel} is copyleft ({lic}) in community scope; legal review required",
                    path=rel))


# ---------------------------------------------------------------------------
# Owner approval verification (fail-closed)
# ---------------------------------------------------------------------------

def _repository_revision() -> str | None:
    """Return ``git rev-parse HEAD`` for this repository, or None if unavailable.

    The approval record is bound to the exact repository revision it was
    approved for. If the revision cannot be determined the gate fails closed:
    no approval is valid without a known revision to bind to.
    """
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return None
    revision = result.stdout.strip()
    return revision or None


def _display_path(path: Path | str) -> str:
    """Return a display-friendly path string (repo-relative when possible)."""
    p = Path(path)
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def _resolve_signing_key(cli_key_file: Path | str | None) -> bytes | None:
    """Resolve the owner verification key from a protected source.

    Precedence:
      1. ``LICENSE_APPROVAL_SIGNING_KEY`` environment variable (raw key bytes).
      2. ``LICENSE_APPROVAL_SIGNING_KEY_FILE`` environment variable (path to a
         key file outside the repository).
      3. The caller-supplied ``--owner-signing-key-file`` CLI argument (local
         development only; production workflows must use the env var so an
         untrusted caller cannot supply their own key and self-authorize).

    Returns None when no key source is available, which fails closed.
    """
    raw_key = os.environ.get("LICENSE_APPROVAL_SIGNING_KEY")
    if raw_key and raw_key.strip():
        return raw_key.strip().encode("utf-8")
    key_file_env = os.environ.get("LICENSE_APPROVAL_SIGNING_KEY_FILE")
    if key_file_env and key_file_env.strip():
        try:
            return Path(key_file_env.strip()).read_bytes().strip()
        except OSError:
            return None
    if cli_key_file is not None:
        try:
            return Path(cli_key_file).read_bytes().strip()
        except OSError:
            return None
    return None
    return None


def verify_owner_approval(approval_record: Path | str,
                          key: bytes | None,
                          target: str,
                          scope_path: Path | str = SCOPE_YAML,
                          now: datetime | None = None) -> tuple[bool, list[str]]:
    """Verify an owner approval record and bind it to the release-gate context.

    Returns ``(owner_authorized, problems)``. ``owner_authorized`` is True only
    when the record is a genuine, unmodified owner decision that:

      * carries a valid HMAC-SHA256 owner signature over its canonical content,
      * uses a supported record schema version,
      * binds to this license scope file by path (``license_scope_ref``) and by
        content digest (``license_scope_digest``),
      * binds to the requested distribution target (``distribution_target``),
      * binds to the current repository revision (``repository_revision`` ==
        ``git rev-parse HEAD``),
      * is currently valid (``status`` == APPROVED_ACTIVE, not revoked, not
        expired, and a non-future ``approved_at``).

    Any shortcoming fails closed: ``owner_authorized`` is False and the
    problems describe why.
    """
    now = datetime.now(timezone.utc) if now is None else now
    problems: list[str] = []
    if key is None:
        key = _resolve_signing_key(None)
    if key is None:
        return False, ["license approval signing key unavailable: set "
                       "LICENSE_APPROVAL_SIGNING_KEY or "
                       "LICENSE_APPROVAL_SIGNING_KEY_FILE, or pass a readable "
                       "--owner-signing-key-file"]

    try:
        data = yaml.safe_load(Path(approval_record).read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return False, [f"license approval record not found: {approval_record}"]
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        return False, [f"license approval record is not valid YAML: {exc}"]
    if not isinstance(data, dict):
        return False, ["license approval record must be a mapping"]
    active = data.get("active")
    if not isinstance(active, dict):
        return False, ["license approval record has no 'active' owner decision block"]

    # Cryptographic authorization: a genuine owner decision, not a tampered copy.
    auth_data = active.get("authorization")
    if not isinstance(auth_data, dict):
        auth_data = {}
    auth = license_auth.Authorization(
        algorithm=str(auth_data.get("algorithm", "")),
        signature=str(auth_data.get("signature", "")),
        signed_digest=str(auth_data.get("signed_digest", "")),
        approved_by=str(auth_data.get("approved_by", "")),
        approved_at=str(auth_data.get("approved_at", "")),
        owner_statement=str(auth_data.get("owner_statement", "")),
    )
    auth_problems = license_auth.verify(active, auth, key, now=now)
    if auth_problems:
        return False, auth_problems

    # Schema version: older schemas that cannot establish license-scope content
    # binding are rejected.
    try:
        record_version = int(active.get("schema_version"))
    except (TypeError, ValueError):
        record_version = None
    if record_version != license_auth.SCHEMA_VERSION:
        problems.append(
            f"unsupported license approval schema version {record_version!r}; "
            f"expected {license_auth.SCHEMA_VERSION}")

    # Scope binding: the approval covers this license scope file (path).
    # A missing or blank reference is rejected outright; relative references
    # are resolved against the repository root for cross-platform comparison.
    scope_ref = str(active.get("license_scope_ref", "")).strip()
    if not scope_ref:
        problems.append("license_scope_ref missing: record does not bind to "
                        "license-scope path")
    else:
        ref_path = Path(scope_ref)
        if not ref_path.is_absolute():
            ref_path = (ROOT / ref_path).resolve()
        else:
            ref_path = ref_path.resolve()
        if ref_path != Path(scope_path).resolve():
            problems.append(
                f"license_scope_ref {scope_ref!r} does not match the scope in use "
                f"{_display_path(scope_path)}")

    # Scope content binding (cryptographic): the approval is bound to the exact
    # bytes of the scope file. Any edit to the scope file invalidates the record
    # even when the path is unchanged.
    try:
        observed_digest = license_auth.scope_content_digest(scope_path)
    except OSError:
        problems.append(f"license scope file not readable: {scope_path}")
        observed_digest = None
    declared_digest = str(active.get("license_scope_digest", "")).strip()
    if not declared_digest:
        problems.append("license_scope_digest missing: record does not bind to "
                        "license-scope content")
    elif observed_digest is not None and declared_digest != observed_digest:
        problems.append(
            "license_scope_digest does not match the license-scope file "
            "contents (scope changed after signing)")

    # Distribution target binding.
    if str(active.get("distribution_target", "")).strip() != target:
        problems.append(
            f"distribution_target {active.get('distribution_target')!r} does "
            f"not match the release target {target!r}")

    # Repository revision binding: the approval is for this exact revision.
    revision = _repository_revision()
    if not revision:
        problems.append("repository revision unavailable (not a git repository)")
    elif str(active.get("repository_revision", "")).strip() != revision:
        problems.append(
            f"repository_revision {active.get('repository_revision')!r} does "
            f"not match the current revision {revision}")

    # The accountable owner must state the decision being made. The signed
    # top-level owner_statement is HMAC-protected; the authorization block's
    # copy must match it, preventing a caller from inserting arbitrary text.
    signed_statement = str(active.get("owner_statement", "")).strip()
    if not signed_statement:
        problems.append("no owner statement recorded for the approval")
    elif str(auth.owner_statement).strip() != signed_statement:
        problems.append("authorization owner_statement does not match the "
                        "signed owner_statement")

    if problems:
        return False, problems
    return True, []


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="OJU Video Forge licensing compliance validator (advisory + release-gate)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--advisory", action="store_true",
                      help="read-only gap report (default)")
    mode.add_argument("--release-gate", action="store_true",
                      help="fail-closed release-gate validation")
    parser.add_argument("--target", choices=["community", "commercial"],
                        help="distribution target for release-gate mode")
    parser.add_argument("--owner-approval-record", type=Path,
                        help="path to a signed owner approval record YAML "
                             "(required to activate release-gate enforcement)")
    parser.add_argument("--owner-signing-key-file", type=Path,
                        help="owner verification key for the approval record "
                             "(required to activate release-gate enforcement)")
    parser.add_argument("--json", action="store_true",
                        help="emit machine-readable JSON report")
    args = parser.parse_args()

    release_gate = args.release_gate

    entries, scope_findings = load_scope()
    findings: list[Finding] = list(scope_findings)

    files = tracked_files()
    manifests = load_dependency_manifests()

    owner_authorized = False
    if release_gate:
        key = _resolve_signing_key(args.owner_signing_key_file)
        if args.owner_approval_record and key is not None:
            owner_authorized, auth_problems = verify_owner_approval(
                args.owner_approval_record, key,
                args.target or "community", SCOPE_YAML)
            for problem in auth_problems:
                findings.append(Finding(
                    "error", "RELEASE-GATE-AUTHORIZATION-PROBLEM", problem))
        elif args.owner_approval_record:
            findings.append(Finding(
                "error", "RELEASE-GATE-INCOMPLETE-AUTHORIZATION",
                "release-gate enforcement requires a readable signing key: "
                "set LICENSE_APPROVAL_SIGNING_KEY or "
                "LICENSE_APPROVAL_SIGNING_KEY_FILE, or pass "
                "--owner-signing-key-file"))

    if release_gate:
        run_release_gate(entries, files, manifests, findings,
                         args.target or "community", owner_authorized)
    else:
        run_advisory(entries, files, manifests, findings)

    output = _render_json(findings) if args.json else _render_human(findings)
    print(output)

    errors = [f for f in findings if f.severity == "error"]
    if release_gate and (errors or not owner_authorized):
        print("\nRELEASE-GATE: FAIL (mandatory evidence missing or not owner-authorized)",
              file=sys.stderr)
        return 1
    if not args.json:
        print(f"\n{len(findings)} finding(s), {len(errors)} error(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
