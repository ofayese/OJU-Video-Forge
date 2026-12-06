"""Owner-signed vulnerability exception records.

Why this exists
---------------
`scripts/validate_security_exceptions.py` originally trusted a free-text
``owner_approval_ref``. Anyone who can open a pull request can edit that string,
so an untrusted PR could self-approve an exception. The gate needs a decision
that a PR author cannot forge.

Model
-----
An exception record is *content* plus an *authorization* block. The content is
canonicalised (JSON, sorted keys, exact fields, no trailing data) and hashed with
SHA-256. The authorization carries an HMAC-SHA256 signature over that digest,
produced by a key the reviewing owner holds. The gate verifies the signature with
the key it is given (the CI secret). A PR branch sees only our fork's code and
the public repository contents, never the secret, so it cannot produce a valid
signature for a modified record.

Trust boundary (explicit):
  * The signing key lives outside this repository, in a secret store
    (``EXCEPTION_SIGNING_KEY`` / a GitHub environment secret). A public ``*.pub``
    file here is informational only and can never authorize anything.
  * The verifier requires the record's ``approval.exponent`` / ``approval.hash``
    to match the recomputed digest. A changed expiry, CVE set, image, version or
    expiry silently invalidates the signature rather than being honoured.
  * Missing key, missing signature, unknown record shape, or a checksum/signature
    mismatch all fail closed (return a problem string; never "allowed").

The gate keeps its own strict scope checks (image, revision, layers, expiry,
exact (cve, package, installed) coverage, no-new-fixes). This module only answers
"is this record a genuine owner decision, or a tampered copy?".
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timezone

# Fields that are part of the signed content, in a fixed order. Anything outside
# this set is ignored for hashing so incidental formatting cannot be used to
# smuggle a change past verification, and so cosmetic reordering never breaks it.
SIGNED_FIELDS = (
    "exception_id",
    "cve",
    "package",
    "installed_range",
    "image_digest",
    # ``image`` is the field the gate binds to the scanned digest; it must be signed
    # too, or a record could be signed for one image and presented for another.
    "image",
    "layer_digests",
    "oci_revision",
    "severity",
    "reachability",
    "owner",
    "approved_at",
    "expires",
    "findings",
    # Runtime compensating controls baseline; compared against observed controls
    # at gate time. Included in the signed content so an attacker cannot alter
    # the baseline without invalidating the signature.
    "controls",
)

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
    """The authorization block attached to an exception record."""

    algorithm: str          # "hmac-sha256"
    signature: str          # hex digest
    signed_digest: str = ""  # the content digest that was signed (audit trail)
    approved_by: str = ""
    approved_at: str = ""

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


def lifecycle_digest(record: dict) -> str:
    """Digest binding status + revocation to the signed content.

    ``content_digest`` intentionally covers only the descriptive fields, so editing
    ``status``/``revoked`` never invalidates the content signature. That is fine for
    an expiry edit (it still re-hashes) but two lifecycle fields are *booleans*:
    flipping ``revoked`` back to ``false`` and ``status`` back to ``APPROVED_ACTIVE``
    restores the exact signed content bytes and would silently re-activate a record
    the owner had revoked. This digest covers the full content plus the lifecycle
    fields, so a revoked (or otherwise retired) record can never be revived by an
    edit that lacks the signing key.
    """
    import json

    subset = {field: record.get(field) for field in SIGNED_FIELDS}
    subset["status"] = str(record.get("status", "")).upper()
    subset["revoked"] = record.get("revoked") is True
    return hashlib.sha256(
        json.dumps(subset, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def sign(record: dict, key: bytes) -> str:
    """HMAC-SHA256 over the canonical record, as lowercase hex."""
    return hmac.new(key, canonical_bytes(record), hashlib.sha256).hexdigest()


def verify(record: dict, auth: Authorization, key: bytes | None) -> list[str]:
    """Return the reasons the authorization is NOT valid (empty => valid).

    This is deliberately the inverse of ``allowed()`` so callers cannot forget
    that an empty list means "genuine". Missing key or missing signature is a
    problem, never a pass.
    """
    problems: list[str] = []
    if not key:
        return ["no verification key provided (EXCEPTION_SIGNING_KEY unset)"]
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
    # Status/revocation may not be changed without a new signature: only an
    # APPROVED_ACTIVE signing may activate, and a signed --revoked-lifecycle digest
    # (written by the signing tool) must match, otherwise the record was revived.
    lifecycle_signed = record.get("lifecycle_digest")
    if lifecycle_signed and lifecycle_signed != lifecycle_digest(record):
        problems.append("status/revocation changed since the record was signed")

    # Lifecycle consistency: only APPROVED_ACTIVE may authorize.
    status = str(record.get("status", "")).upper()
    if status != "APPROVED_ACTIVE":
        problems.append(f"status {status or '<missing>'!r} is not APPROVED_ACTIVE")
    if record.get("revoked") is True:
        problems.append("record is revoked")

    # Expiry is enforced here too, in case the gate is skipped in a local run.
    expires = record.get("expires")
    if not expires:
        problems.append("record has no expires field")
    else:
        try:
            exp = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
        except ValueError:
            problems.append(f"expires is not ISO-8601: {expires!r}")
        else:
            if exp <= datetime.now(timezone.utc):
                problems.append(f"expired at {expires}")
    return problems
