# Owner Signing Command — SECEX-2026-001

The owner must execute this command personally. Do not expose the key in chat or logs.

## Command

```powershell
python scripts/author_exception_record.py sign `
  --input docs/reviews/security-exceptions-pending.yaml `
  --key-file C:\Users\akoso\AppData\Local\OJU-Video-Forge\Secrets\exception.key `
  --owner-statement "Accept residual risk for 50 HIGH findings in narration image ovf-narration@sha256:b3b2cbd8c69c62b3f639b0255f8aaf912a04a3cbf216ae40e151d6496f0f14e4; no fix available; expires 2027-01-04T23:59:59Z" `
  --output docs/reviews/security-exceptions-signed.yaml
```

## What this does

- Reads the unsigned DRAFT from `docs/reviews/security-exceptions-pending.yaml`
- Sets `status: APPROVED_ACTIVE`
- Computes HMAC-SHA256 signature over the canonical signed fields using the key at `exception.key`
- Writes the signed record to `docs/reviews/security-exceptions-signed.yaml` (separate file — does NOT overwrite `docs/reviews/security-exceptions.yaml`)
- The `lifecycle_digest` is bound so the record cannot be revived without re-signing

## Pre-signing verification (already complete)

| Property | Value | Verified |
|----------|-------|----------|
| Config digest | `sha256:b3b2cbd8c69c62b3f639b0255f8aaf912a04a3cbf216ae40e151d6496f0f14e4` | Matches Trivy ImageID |
| OCI revision | `15cc2b7` | Matches Dockerfile LABEL |
| Layer count | 15 diff_ids | Matches manifest |
| HIGH findings | 50 | Matches Trivy scan |
| CRITICAL findings | 0 | Matches Trivy scan |
| Expiration | `2027-01-04T23:59:59Z` | Future (valid) |
| Signing key file | `exception.key` (64 bytes) | Present |
| GitHub secret `EXCEPTION_SIGNING_KEY` | Configured | Present |

## After signing

The owner integrates the signed `active:` block into `docs/reviews/security-exceptions.yaml`, preserving any historical and revoked entries, then commits to `main`. CI will then verify the signature against `EXCEPTION_SIGNING_KEY` and pass the narration gate.
