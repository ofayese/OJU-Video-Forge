# OJU Video Forge — Release Compliance Checklist (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This checklist must be completed for every release of OJU Video Forge Community Edition (when the Community Edition license is activated).

## Pre-Release Validation

### License Compliance

- [ ] **LICENSE file present** in repository root (Apache 2.0 text)
- [ ] **NOTICE file present** with copyright and attribution notices
- [ ] **THIRD-PARTY-NOTICES.md** updated and included in release artifacts
- [ ] **MODEL-LICENSES.md** updated for bundled models
- [ ] All source files retain copyright headers
- [ ] No GPL/AGPL code in community scope (except isolated services)
- [ ] All dependencies have approved licenses (per LICENSE-INVENTORY.csv)

### Dependency Verification

- [ ] `requirements.lock.txt` matches `requirements.txt` (pip-tools sync)
- [ ] `requirements-narration.lock.txt` matches source
- [ ] `requirements-narration-tts.lock.txt` matches source
- [ ] `frontend/package-lock.json` matches `package.json`
- [ ] No unpinned dependencies in lockfiles
- [ ] `scripts/check_dependency_locks.py` passes

### Security Validation

- [ ] Active SECEX-* exception valid and unexpired (e.g., SECEX-2026-002)
- [ ] Narration image Trivy scan: 0 CRITICAL, HIGH findings covered by active exception
- [ ] API/Worker/Docling images: 0 CRITICAL, 0 HIGH (or exceptions documented)
- [ ] Dependency vulnerability scan: 0 CRITICAL (GitHub Dependabot)
- [ ] Secret scan: 0 findings in tracked source
- [ ] SBOM generated for all images (CycloneDX)

### Build Verification

- [ ] Narration image builds from `services/narration/Dockerfile` (hardened FFmpeg)
- [ ] Narration image config digest matches expected
- [ ] Narration image OCI revision matches git commit
- [ ] Narration image layer count verified
- [ ] All images build reproducibly (`scripts/reproducible_image.py`)
- [ ] GHCR push succeeds with correct digest

### Functional Testing

- [ ] Unit tests pass: `python -m pytest tests/ -q`
- [ ] Frontend tests pass: `cd frontend && npm test`
- [ ] Frontend typecheck: `cd frontend && npm run typecheck`
- [ ] Frontend build: `cd frontend && npm run build`
- [ ] Desktop tests pass (if applicable)
- [ ] Integration tests pass (with test DB/Redis)
- [ ] Acceptance harness passes (synthetic media)

### Documentation

- [ ] CHANGELOG.md updated
- [ ] Version bumped in `pyproject.toml` and `frontend/package.json`
- [ ] README.md current
- [ ] Architecture decision records (ADRs) updated if applicable
- [ ] Security exception register current

## Release Artifacts

### GitHub Release

- [ ] Git tag created: `vX.Y.Z`
- [ ] Release notes generated from CHANGELOG
- [ ] Source code archives attached (auto by GitHub)
- [ ] SBOM artifacts attached
- [ ] NOTICE and THIRD-PARTY-NOTICES included

### Container Images (GHCR)

- [ ] `ghcr.io/ofayese/oju-video-forge-api:vX.Y.Z`
- [ ] `ghcr.io/ofayese/oju-video-forge-worker:vX.Y.Z`
- [ ] `ghcr.io/ofayese/oju-video-forge-narration:vX.Y.Z`
- [ ] `ghcr.io/ofayese/oju-video-forge-docling-ocr:vX.Y.Z`
- [ ] All images tagged with `latest` (if stable)
- [ ] Multi-arch manifests (amd64, arm64 if applicable)
- [ ] Image digests recorded in release notes

### Desktop Installers (Platforms to be Determined)

- [ ] Windows: `.exe` (NSIS) / `.msi` (if supported)
- [ ] macOS: `.dmg` (Apple Silicon + Intel) (if supported)
- [ ] Linux: `.AppImage` / `.deb` / `.rpm` (if supported)
- [ ] All installers code-signed (Windows/macOS) (if signing infrastructure available)
- [ ] Installer EULA displayed (Commercial) or Apache notice (Community)
- [ ] Brand assets replaced for community builds
- [ ] Installers uploaded to GitHub Releases

### Model Artifacts

- [ ] Kokoro model license included
- [ ] spaCy model license included
- [ ] Model SHA-256 checksums published

## Post-Release

- [ ] Security exception register updated if new scan
- [ ] Dependabot PRs reviewed for next cycle
- [ ] Release announcement drafted
- [ ] Changelog published to docs
- [ ] Version pinned in deployment configs

## Sign-Off

| Role | Name | Approval | Date |
|------|------|----------|------|
| Release Engineer | | | |
| Security Owner | | | |
| Legal/Compliance | | | |
| Product Owner | | | |

---
DRAFT — NOT APPROVED — NOT EFFECTIVE