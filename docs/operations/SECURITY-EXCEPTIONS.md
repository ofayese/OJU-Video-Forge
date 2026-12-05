# Security exceptions — authoring, approval, and CI enforcement

Status: **implemented, no exception active.** The narration HIGH/CRITICAL gate
still blocks the image. This document describes how an owner may _legitimately_
accept a residual vulnerability, and why an untrusted pull request cannot.

## Why a free-text approval was removed

The original gate honoured `active.owner_approval_ref: "SECEX-..."`. Any
contributor who can open a PR can type that string, so the "approval" was
forgeable. It has been replaced with an owner **signature** that a PR author
cannot produce.

## Trust boundary

| Party                           | Holds                                        | Can authorize? |
| ------------------------------- | -------------------------------------------- | -------------- |
| Repository / PR branch          | code, the template manifest, public files    | **no**         |
| CI (`pull_request` from a fork) | no `EXCEPTION_SIGNING_KEY`                   | **no**         |
| CI (`main`, protected)          | `EXCEPTION_SIGNING_KEY` (environment secret) | verifies only  |
| Accountable owner               | the signing key, offline                     | **yes**        |

The signing key never enters the repository or a PR. `scripts/exception_authorization.py`
documents the model; `docs/reviews/security-exceptions.yaml` is a template with
**no** `active:` block, so the gate fails closed today.

## Lifecycle

`DRAFT → PENDING_OWNER_APPROVAL → APPROVED_ACTIVE → EXPIRED | REVOKED | REMEDIATED`

Only `APPROVED_ACTIVE`, unexpired, unrevoked, and carrying a **verified**
signature authorizes anything. The gate also independently checks image digest,
OCI revision, layer content, exact `(cve, package, installed)` coverage, and that
no `FixedVersion` has appeared.

## Authoring a record (owner)

```powershell
# 1. Draft from the current scan (no signature; cannot authorize).
python scripts/author_exception_record.py draft `
  --trivy narration.trivy.json `
  --image sha256:<image-digest> --revision <commit-sha> `
  --exception-id SECEX-2026-001 --owner "Name <email>" `
  --expires 2026-12-31T23:59:59Z --output draft.yaml

# 2. Review draft.yaml against the owner-decision register, then sign.
#    Refuses a past expiry, a missing owner statement, or a non-active status.
python scripts/author_exception_record.py sign `
  --input draft.yaml --key-file C:\secure\exception.key `
  --owner-statement "I accept the residual risk for the stated window." `
  --output docs/reviews/security-exceptions.yaml   # as the `active:` block

# 3. Revoke (writes REVOKED, strips the signature, keeps the history).
python scripts/author_exception_record.py revoke `
  --input active.yaml --reason "fix published in trixie" --output revoked.yaml
```

The signed fields are `exception_id, cve, package, installed_range, image_digest,
oci_revision, severity, reachability, owner, approved_at, expires, findings`
(`scripts/exception_authorization.py:SIGNED_FIELDS`). Changing any of them
invalidates the signature.

## CI enforcement

`.github/workflows/ci-security.yml` passes `--signing-key-file` only when
`secrets.EXCEPTION_SIGNING_KEY` is present. A fork PR, or a branch whose record
was edited after signing, fails closed. The raw Trivy findings are always
preserved and uploaded as evidence; an exception never removes a finding from the
scan or the artifact.

## Expiration and reassessment

- Approvals are time-limited. The review horizon defaults to **30 days**.
- `.github/workflows/security-exception-review.yml` runs weekly (and on demand),
  produces `exception-review-report`, and **never renews anything**. It fails the
  check when an active exception is expired or an upstream fix has appeared.
- `scripts/reassess_security_exceptions.py` is the same check, runnable offline
  (`--debian-tracker`, `--kev`, `--scan` are all optional).

Reassessment triggers: expiry; a `FixedVersion` appearing in trixie; a new
HIGH/CRITICAL in the image; installed-version drift; a CVE entering CISA KEV;
severity increase; a material runtime/architecture change.

## Required owner action to activate any exception

1. Decide per finding using `docs/reviews/owner-decision-register-56-findings-2026-12-02.md`.
2. Store the signing key as the `EXCEPTION_SIGNING_KEY` environment secret.
3. Draft → review → `sign`, committing only the signed `active:` block.
4. Merge through the protected path. The gate then passes **only** for the exact
   signed scope, and the scan evidence still lists every finding.

No exception is active today, and this document does not activate one.
