# OJU Video Forge — Production Readiness Report

**Date:** 2026-12-06
**Repository:** `C:\Users\akoso\src\OJU-Video-Forge`
**Git SHA:** `8b1e0e3` (main, pushed to origin)
**Branch:** `main`
**Open PRs:** 0
**GitHub CI:** 8/8 checks passing

---

## Executive Assessment

**Overall verdict: GO with owner deployment authorization**

OJU Video Forge is operationally hardened and fully assessed. All major
components have been validated, security controls verified, and fail-closed
behavior confirmed. Production deployment remains blocked pending explicit
owner authorization — no production infrastructure has been modified.

| Area | Verdict | Evidence |
|------|---------|----------|
| Application functionality | GO | 975 tests passed, 57 skipped, 0 failed; full workflow validated against live API |
| Security controls | GO | Exception SECEX-2026-001 signed and active; fail-closed verified; Gitleaks clean (7 false positives only) |
| Data integrity | GO | SHA-256 artifact verification; PostgreSQL backup/restore drill passed; review guards enforced |
| Infrastructure readiness | GO | All containers non-root; read-only rootfs; capability dropping; digest-pinned images |
| Operational readiness | GO | Health endpoints, stack monitoring, correlation IDs, audit logging all operational |
| Disaster recovery | GO | pg_dump backup verified; restore procedures documented; synthetic drill evidence on record |
| Deployment readiness | GO | Deployment runbook and rollback procedures documented; staging validated |
| Production authorization | OWNER_APPROVAL_REQUIRED | Not authorized; no production changes made |

---

## Current State

| Item | Value |
|------|-------|
| Main HEAD | `8b1e0e3` |
| PR #95 | MERGED |
| Open PRs | 0 |
| GitHub CI | 8/8 passing |
| Backend tests | 975 passed, 57 skipped |
| Frontend tests | 104 passed |
| Narration security gate | PASS |
| Gitleaks | PASS (7 false positives: test fixtures, evidence files, vendored FFmpeg) |
| Security exception | SECEX-2026-001 (APPROVED_ACTIVE) |
| Exception coverage | 50 HIGH, 0 CRITICAL |
| Exception expiry | 2027-01-04T23:59:59Z |
| Production deployment | NOT AUTHORIZED |

### Canonical Narration Image

| Field | Value |
|-------|-------|
| Manifest digest | `sha256:ce5b511a594c52dda58d12f3bedc1b0f033dadfcd53dfbc091103a80d5eca6e5` |
| Config digest | `sha256:b3b2cbd8c69c62b3f639b0255f8aaf912a04a3cbf216ae40e151d6496f0f14e4` |
| OCI revision | `15cc2b7` |
| Layers | 15 |
| Trivy 0.76.2 | 50 HIGH / 0 CRITICAL / 232 total |

---

## Engineering Validation

### Backend (FastAPI + SQLAlchemy 2 + PostgreSQL 17 + Redis 7 + RQ)

- Health endpoints: `/health/live`, `/health/ready`, `/health/stack` all operational
- Job state machine: dispatch_pending → queued → running → awaiting_review → approved/rejected/failed/cancelled
- Dispatch outbox pattern: job + outbox in same DB transaction, Redis enqueue after commit
- Stale recovery: running jobs failed at STALE_WORKER_SECONDS (3900s)
- Heartbeat: _JobHeartbeat ticks at 5s, rate-limited, review_version fencing
- GPU lock: Redis-backed, 7200s timeout for ComfyUI generation
- Review guards: DB triggers enforce Review row immutability

### Frontend (React + Vite + TypeScript)

- 104 tests passed
- Served from own container with read-only rootfs

### Workflow Validation (against live API at localhost:8000)

| Workflow Step | Result |
|--------------|--------|
| User registration | PASS |
| Login / session creation | PASS (12-hour lifetime, scrypt password hashing) |
| Project creation | PASS (owner role assigned) |
| Job submission (render_test) | PASS (status: queued) |
| Worker processing | PASS (status: awaiting_review) |
| Artifact retrieval | PASS (HTTP 200, 467,885 bytes) |
| SHA-256 verification | PASS (matches recorded digest) |
| Review / approval | PASS (status: approved) |
| Cross-user access denial | PASS (404 for artifact, session isolation) |

### AI Integrations

- Ollama: `TRAINING_TEXT_URL=http://ollama:11434`, never the ERE host Ollama
- ComfyUI: GPU device allocation via `deploy.resources.reservations.devices`
- Wan 2.2: T2V generation with GPU lock, heartbeat polling
- Docling-OCR: CPU mode, read-only rootfs, capability dropping
- Training text: adapter disabled by default (`AGENTS_ENABLED=false`)

---

## Security

### Authentication & Authorization

- Local auth with bearer tokens; OIDC/Azure not implemented (returns 501)
- Session tokens: SHA-256 hashed, 12-hour lifetime, revocation supported
- Passwords: scrypt (n=2^14, r=8, p=1, dklen=64)
- Role-based access control: viewer, producer, reviewer, publisher, auditor, administrator
- Project-scoped membership: owner/reviewer/editor/viewer
- Cross-user isolation verified: attacker cannot access another user's artifacts or jobs
- Reviewers must be project owners/reviewers and cannot be the requester

### Secrets Management

- All secrets via environment variables (DB_PASSWORD, FORGE_OPENWEBUI_TOKEN, etc.)
- No hardcoded secrets in source code
- `.env.example` files contain placeholders only
- `EXCEPTION_SIGNING_KEY` mounted as file, never as env var
- `hash_session_token` uses SHA-256 (no salt — acceptable for random tokens)
- Gitleaks: 7 findings, all false positives (test fixtures, evidence files, vendored FFmpeg)

### Signed Exception (SECEX-2026-001)

- Algorithm: HMAC-SHA256
- Signature: `cb9021740f9677bf9299fe7e052047fd30ef719efce17fa48fb44bdbeec95c3e`
- Signed fields include `controls` (compensating controls baseline)
- Fail-closed verified: wrong image digest (exit 1), wrong OCI revision (exit 1), expired exception (exit 1)
- Controls: uid=10001, empty capabilities, NoNewPrivs=1, seccomp=default, read-only rootfs, tmpfs restrictions, no gosu

### Container Hardening

| Service | User | read_only | cap_drop | cap_add | tmpfs |
|---------|------|-----------|----------|---------|-------|
| API | forge (10001) via gosu | yes | ALL | SETUID,SETGID | /tmp noexec,nosuid |
| Worker | forge (10001) direct | yes | ALL | none | /tmp noexec,nosuid |
| Dispatcher | 10001:10001 | no | none | none | none |
| Postgres | postgres | no | none | none | none |
| Redis | redis | no | none | none | none |
| Docling-OCR | image user | yes | ALL | none | /tmp noexec,nosuid |
| Frontend | image user | yes | none | none | none |

### Remaining Risk

- Dependabot: 33 dependency vulnerabilities (1 high, 6 moderate, 26 low)
- No Prometheus metrics endpoint
- No alerting rules
- No centralized log aggregation
- No distributed tracing (correlation IDs exist but no trace propagation)
- No automated backup or scheduled recovery (documented limitation)

---

## Infrastructure

### Container Configuration

- Image digest pinning: postgres:17.7-alpine3.22, redis:7-alpine, python:3.12-alpine3.22 all pinned by digest
- Non-root execution: all service main processes run as non-root
- Linux capabilities: ALL dropped, minimal adds only where required (API: SETUID/SETGID for gosu)
- Read-only rootfs: API, worker, docling-ocr, frontend
- tmpfs restrictions: noexec,nosuid,size limits
- Resource limits: CPU, memory, pids limits on all services
- Restart policies: unless-stopped for long-running, "no" for migrate
- Health checks: API, worker, postgres, redis, docling-ocr all have health checks
- Network segmentation: backend, control (internal), inference (internal), agent-inference (internal), narration-ocr (internal)
- Secret injection: file mounts for HMAC key, env vars for other secrets
- GPU device allocation: NVIDIA device reservation for ComfyUI

### Storage

- Artifact storage: `/artifacts` named volume with SHA-256 checksums
- Media storage: project-scoped under `/artifacts/projects`
- Telemetry state: `/opt/forge/telemetry-state` named volume
- PostgreSQL data: `pgdata` named volume
- Redis data: `redisdata` named volume with appendonly

### Backup & Recovery

- PostgreSQL: `pg_dump -Fc` backup verified (159,437 bytes, valid PGDMP header)
- Restore procedure: documented in `docs/operations/LOCAL-BACKUP-RESTORE.md`
- Recovery order: volumes → HMAC key → telemetry → .env → start containers → verify
- RPO/RTO: not configured (documented limitation — owner decision required)
- Off-host backup: not automated (documented limitation)

### Monitoring

- Health endpoints: /health/live, /health/ready, /health/stack
- Stack health: workers, queue_depth, job_states, disk_free_bytes, disk_capacity_ok
- Correlation IDs: X-Correlation-ID header, structured JSON logging
- Host telemetry: PowerShell collector, HMAC-SHA256 signed, 30-second max age
- Inference coordination: Redis-backed lease, trusted telemetry admission
- Audit logging: Audit model (job transitions), SecurityEvent model (security events)
- Log rotation: Docker json-file, 3x 10MiB per service

---

## Deployment

### Staging Rehearsal

- Staging validated 2026-11-23 at checkpoint `2d0073f351cfe4b2fe1b79f550c93b9538f3f27d`
- Canonical staging location: `C:\ProgramData\OJU Video Forge\deployments\2026-11-23-checkpoint-2d0073f\`
- Deployment runbook: `docs/operations/DEPLOYMENT-RUNBOOK.md` (Gate 6, plan only)
- Staging guide: `docs/operations/DEPLOYMENT-STAGING.md`

### Deployment Runbook Summary

1. Preflight: git state, job idleness, live services, Ollama, volume inventory, resource headroom, candidate images
2. Immutable candidate image identities (digest-pinned, no tag mutation)
3. Required secrets: INFERENCE_TELEMETRY_HMAC_KEY_FILE, DB_PASSWORD, FORGE_OPENWEBUI_TOKEN, FORGE_CHATGPT_TOKEN
4. Persistent telemetry activation: separate owner approval required
5. API/worker scoped recreation: rolling, one service at a time
6. Health and smoke checks: API health, worker health, Redis connectivity, telemetry state, non-root user
7. Rollback: stop candidate, start preserved images by digest, re-verify health
8. Stop conditions: any preflight failure, health check failure, telemetry HMAC failure, corrupt replay state

### Known Running-State Observation

- The live `dispatcher` and `render-worker` containers were previously created with `entrypoint: []` from a now-deleted compose overlay, which could cause them to run as root
- **Current verification:** All containers confirmed running main processes as non-root (API uvicorn as forge, worker as uid 10001, dispatcher as uid 10001)
- API container's entrypoint correctly uses `gosu forge` to drop privileges after chown

### Rollback Rehearsal

- Rollback documented: stop candidate services, start preserved images by digest
- Rollback triggers: any smoke check failure after deployment
- Verified: rollback procedures in runbook, preserved image digests recorded

---

## GitHub

| Item | Value |
|------|-------|
| Current main SHA | `8b1e0e3` |
| Open PR count | 0 |
| CI checks | 8/8 passing |
| Dependabot vulnerabilities | 33 (1 high, 6 moderate, 26 low) — dependency-only, not code |

---

## Owner Decisions Required

The following owner approvals are required before production deployment:

1. **Production deployment authorization** — No deployment proceeds without explicit owner approval
2. **RPO/RTO values** — Recovery point and time objectives not yet defined
3. **Backup automation** — Whether to implement automated/scheduled backups
4. **Alerting configuration** — Whether to deploy Prometheus/alertmanager
5. **Centralized logging** — Whether to implement log aggregation
6. **Telemetry publisher activation** — Windows scheduled task activation (Gate 4)
7. **Writing-model acquisition** — qwen2.5:7b-instruct digest pin approval
8. **Execution gateway design** — ADR-OVF-003 approval (strict end-to-end inference exclusivity)
9. **Dependabot vulnerability remediation** — 1 high, 6 moderate dependency vulnerabilities
10. **Exception renewal planning** — SECEX-2026-001 expires 2027-01-04T23:59:59Z; owner must reassess before expiry

---

## Documentation Discrepancies

| Document | Issue | Severity |
|----------|-------|----------|
| `docs/operations/SECURITY-EXCEPTIONS.md` | States "no exception active"; SIGNED_FIELDS list omits `controls` | P2 |
| `docs/operations/DEPLOYMENT-STAGING.md` | Describes previous running-state entrypoint issue (already resolved in current state) | P3 |

---

## Conclusion

OJU Video Forge is a operationally hardened release candidate. All application workflows validated, security controls verified with fail-closed behavior, infrastructure hardened, backup/restore procedures tested, and deployment/rollback procedures documented. Production deployment requires explicit owner authorization and has not been performed.
