"""Owner-signed license approval records for the licensing release gate.

Why this exists
---------------
`scripts/validate_licenses.py` originally trusted a bare ``--owner-authorized``
CLI flag. Any caller can supply that flag, so an untrusted invocation could
self-authorize release-gate enforcement. The gate needs a decision that a caller
cannot forge: an owner-signed approval record whose signature is verified
independently of the flag.

Model
-----
A license approval record is *content* plus an *authorization* block. The
content is canonicalised (JSON, sorted keys, exact fields) and hashed with
SHA-256. The authorization carries an HMAC-SHA256 signature over that digest,
produced by a key the reviewing owner holds. The gate verifies the signature
with the key it is given. A caller who does not hold the key cannot produce a
valid signature for a modified record, so a forged or tampered approval fails
closed.

The record content is bound to:

  * the approved license scope (`license_scope_ref` + `scope_paths` + `license`),
  * the distribution target (`distribution_target`),
  * the repository revision (`repository_revision`, checked against `git rev-parse HEAD`),
  * the authorization lifecycle (`status` and `revoked` are HMAC-signed fields,
    so an edit cannot revive or re-approve a record without the owner's key),
  * the validity window (`approved_at`, `expires`).

Trust boundary (explicit):
  * The signing key lives outside this repository, in a secret store. The gate
    verifies with an independently provisioned owner key (via the
    `LICENSE_APPROVAL_SIGNING_KEY` or `LICENSE_APPROVAL_SIGNING_KEY_FILE`
    environment variable), never with a caller-supplied key. A public key file
    here is informational only and can never authorize anything.
  * Missing key, missing signature, unknown record shape, or a checksum /
    signature mismatch all fail closed (return a problem string; never "allowed").
  * Advisory mode is unaffected: it stays read-only, non-blocking, and never
    consults an approval record.

This module only answers "is this record a genuine owner decision, or a
tampered copy?". The gate keeps its own strict scope checks.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# Fields that are part of the signed content, in a fixed order. Anything outside
# this set is ignored for hashing so incidental formatting cannot be used to
# smuggle a change past verification, and cosmetic reordering never breaks it.
# status and revoked are signed fields: flipping them invalidates the HMAC so
# a revoked / retired record cannot be revived without the owner's key.
SIGNED_FIELDS = (
    "schema_version",
    "approval_id",
    "license_scope_ref",
    "license_scope_digest",
    "scope_paths",
    "license",
    "distribution_target",
    "repository_revision",
    "status",
    "revoked",
    "owner",
    "approved_at",
    "expires",
    "owner_statement",
)

# Current record schema version. Records created under an older schema that
# cannot establish license-scope content binding are rejected by the gate.
SCHEMA_VERSION = 1

LIFECYCLE_STATES = (
    "DRAFT",
    "PENDING_OWNER_APPROVAL",
    "APPROVED_ACTIVE",
    "EXPIRED",
    "REVOKED",
    "REMEDIATED",
)


@dataclass(frozen=True)
class Authorization:
    """The authorization block attached to a license approval record."""

    algorithm: str          # "hmac-sha256"
    signature: str          # hex digest
    signed_digest: str = ""  # the content digest that was signed (audit trail)
    approved_by: str = ""
    approved_at: str = ""
    owner_statement: str = ""

    def is_present(self) -> bool:
        return bool(self.signature.strip()) and self.algorithm == "hmac-sha256"


def canonical_bytes(record: dict) -> bytes:
    """Deterministic byte encoding of the signed fields only."""
    import json

    subset = {field: record.get(field) for field in SIGNED_FIELDS}
    return json.dumps(subset, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def content_digest(record: dict) -> str:
    return hashlib.sha256(canonical_bytes(record)).hexdigest()


def scope_content_digest(path: Path | str) -> str:
    """SHA-256 of the exact bytes of the license-scope file.

    Used to bind an approval record to the *contents* of the scope file, not
    merely its path. Any edit to the scope file (even one that preserves the
    path) changes this digest and invalidates the record's content binding.
    """
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


def sign(record: dict, key: bytes) -> str:
    """HMAC-SHA256 over the canonical record, as lowercase hex."""
    return hmac.new(key, canonical_bytes(record), hashlib.sha256).hexdigest()


def _parse_timezone_aware(value: str, field: str) -> list[str]:
    """Parse a timezone-aware ISO-8601 timestamp and reject naive or malformed values.

    Returns a list of problem strings (empty when valid). Callers apply
    field-specific range checks (e.g. approved_at must not be in the future;
    expires must not be in the past).
    """
    problems: list[str] = []
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        problems.append(f"{field} is not ISO-8601: {value!r}")
        return problems
    if parsed.tzinfo is None:
        problems.append(f"{field} is timezone-less: {value!r}")
    return problems


def verify(record: dict, auth: Authorization, key: bytes | None, now: datetime | None = None) -> list[str]:
    """Return the reasons the authorization is NOT valid (empty => valid).

    This is deliberately the inverse of ``allowed()`` so callers cannot forget
    that an empty list means "genuine". Missing key or missing signature is a
    problem, never a pass.
    """
    now = datetime.now(timezone.utc) if now is None else now
    problems: list[str] = []
    if not key:
        return ["no verification key provided (LICENSE_APPROVAL_SIGNING_KEY unset)"]
    if not auth.is_present():
        return ["no owner signature present"]
    if not str(auth.approved_by).strip() and not str(record.get("owner", "")).strip():
        return ["no accountable owner identified (approved_by/owner is empty)"]
    expected = sign(record, key)
    if not hmac.compare_digest(expected, auth.signature.lower()):
        problems.append("signature does not match the record (record was modified)")
    recomputed = content_digest(record)
    if auth.signed_digest and auth.signed_digest != recomputed:
        problems.append("record digest does not match the signed digest")

    # Lifecycle consistency: only APPROVED_ACTIVE may authorize. These fields
    # are HMAC-signed so they cannot be flipped without the owner's key.
    status = str(record.get("status", "")).upper()
    if status != "APPROVED_ACTIVE":
        problems.append(f"status {status or '<missing>'!r} is not APPROVED_ACTIVE")
    if record.get("revoked") is True:
        problems.append("record is revoked")

    # Approval timestamp: must be present, timezone-aware, and not in the future.
    approved_at = record.get("approved_at")
    if not approved_at:
        problems.append("record has no approved_at field")
    else:
        problems.extend(_parse_timezone_aware(approved_at, "approved_at"))
        try:
            parsed_approved = datetime.fromisoformat(str(approved_at).replace("Z", "+00:00"))
        except ValueError:
            pass
        else:
            if parsed_approved.tzinfo is not None and parsed_approved > now:
                problems.append(f"approved_at is in the future: {approved_at}")

    # Expiry: must be present, timezone-aware, and not already expired.
    expires = record.get("expires")
    if not expires:
        problems.append("record has no expires field")
    else:
        problems.extend(_parse_timezone_aware(expires, "expires"))
        try:
            exp = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
        except ValueError:
            pass
        else:
            if exp.tzinfo is not None and exp <= now:
                problems.append(f"expired at {expires}")
    return problems
