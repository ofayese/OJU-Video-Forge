# OJU Video Forge — Licensing Policy (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This document describes the proposed licensing architecture for OJU Video Forge. It does not create legal obligations until formally approved by the copyright owner and applied with an effective date.

## 1. Licensing Architecture Overview

### 1.1 Open-Core Model (Proposed)

OJU Video Forge proposes adopting an open-core licensing model with two distinct editions:

| Edition | License | Scope |
|---------|---------|-------|
| **Community Edition** | Apache License 2.0 (proposed) | Core platform, APIs, schemas, rendering engine, job orchestration, frontend, desktop shell, AI provider integrations |
| **Commercial Edition** | Proprietary (separate agreement, proposed) | Enterprise features, premium support, advanced analytics, compliance modules, commercial service interfaces |

### 1.2 Boundary Principle

Community edition functionality **must not depend** on commercial modules to remain operational. Commercial modules extend but never gate core workflows.

## 2. Component Classification

### 2.1 Community Edition (Proposed Apache 2.0)

```
app/                          # Core FastAPI application
├── api.py                    # REST API endpoints
├── auth.py                   # Authentication & authorization
├── core.py                   # Data models & state machines
├── dispatcher.py             # Job dispatch & outbox
├── worker.py                 # Render worker entrypoint
├── rendering.py              # Timeline & subtitle rendering
├── narration.py              # Narration pipeline
├── narration_jobs.py         # Narration job execution
├── audio_workflows.py        # Audio processing workflows
├── review.py                 # Human review workflows
├── agents.py                 # Agent adapter (disabled by default)
├── training.py               # Training draft generation
├── comfyui.py                # ComfyUI integration
├── inference_coordination.py # Inference leases
├── host_telemetry.py         # Telemetry collection
├── private_storage.py        # Media storage abstraction

frontend/                     # React + Vite + TypeScript frontend
├── src/                      # Source code
├── package.json              # Dependencies

desktop/                      # Electron desktop application
├── electron/                 # Main process, preload, IPC
├── forge.config.*            # Electron Forge configuration

scripts/                      # Operational scripts
├── narration_*.sh            # Narration build utilities
├── capture_security_controls.py
├── validate_security_exceptions.py
├── export_openapi.py
├── reproducible_image.py

compose*.yaml                 # Docker Compose configurations
alembic/                      # Database migrations
tests/                        # Test suite
```

### 2.2 Commercial Edition (Proprietary — Proposed, Not Implemented)

```
commercial/                   # Separate directory (not in community repo; does not exist)
├── enterprise_auth/          # SSO, LDAP, advanced RBAC (not implemented)
├── analytics/                # Usage analytics, reporting (not implemented)
├── compliance/               # Audit trails, regulatory modules (not implemented)
├── support/                  # Premium support interfaces (not implemented)
├── marketplace/              # Plugin marketplace (not implemented)
```

**No commercial modules are currently implemented.** This structure records the proposed approach for future consideration.

### 2.3 Third-Party Components (Original Licenses Preserved)

All third-party dependencies retain their original licenses. See `THIRD-PARTY-NOTICES.draft.md`.

### 2.4 AI Model Weights (Individually Licensed)

Model weights are not covered by the Apache 2.0 license. See `MODEL-LICENSES.draft.md`.

### 2.5 Brand Assets (Reserved Rights)

Trademarks, logos, and brand identity are reserved. See `TRADEMARKS.draft.md`.

## 3. Apache License 2.0 — Community Edition Terms (Proposed)

The unmodified Apache License 2.0 text is provided in `APACHE-2.0.draft.txt`.

Key provisions:
- Permissive: allows commercial use, modification, distribution
- Patent grant: contributors grant patent licenses
- No copyleft: derivative works may use different licenses
- Attribution required: preserve notices, license copy
- No warranty: software provided "as is"

## 4. Contributor Requirements (Proposed)

All contributors to the Community Edition must:
1. Certify Developer Certificate of Origin (DCO 1.1) for each commit (`git commit -s`)
2. Ensure contributions are original work or properly licensed
3. Not introduce copyleft (GPL/AGPL) dependencies into community scope

**No separate Contributor License Agreement (CLA) is required.** The DCO sign-off is the sole contributor certification, following the inbound=outbound model used by Apache projects.

## 5. Relicensing Constraints (Proposed)

- Existing contributions under Apache 2.0 cannot be revoked
- New contributions follow Apache 2.0 unless commercial-only
- Copyright ownership remains with contributors; OJU Video Forge receives license grant
- **Dual-licensing identical source code** (same code under both Apache 2.0 and proprietary terms) would require a separate contributor agreement granting sufficiently broad rights from every relevant copyright holder. This is **not** automatic and is not granted by the DCO or inbound=outbound alone.

## 6. Distribution Rules

### 6.1 Community Edition Distribution (Proposed)

- Source: GitHub repository (public)
- Binaries: GitHub Releases, Docker Hub/GHCR
- Must include: LICENSE, NOTICE, THIRD-PARTY-NOTICES

### 6.2 Commercial Edition Distribution (Proposed)

- Private repositories
- Customer-specific builds
- Separate EULA — see `COMMERCIAL-EULA.draft.md`

## 7. Compliance Checklist

See `RELEASE-COMPLIANCE-CHECKLIST.md` for release-time verification steps.

## 8. Governance

- Licensing changes require owner approval
- Security exceptions (SECEX-*) remain unaffected
- Production deployment authorization unchanged
- Public desktop release authorization unchanged

## 9. Effective Date

This policy becomes effective only upon:
1. Owner written approval
2. Creation of operative LICENSE file
3. Publication of NOTICE and THIRD-PARTY-NOTICES
4. GitHub repository license detection activation

**Until then: DRAFT — NOT APPROVED — NOT EFFECTIVE**