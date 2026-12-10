# OJU Video Forge — Contributing Guidelines (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This document describes the proposed contribution process for OJU Video Forge Community Edition. It becomes effective only when the licensing proposal is approved and the Community Edition license is activated.

## 1. Contribution Terms

By submitting a pull request to the Community Edition repository, you certify that:

1. **Original Work**: The contribution is your original creation, or you have the right to submit it under the Apache License 2.0.
2. **License Grant**: You grant the OJU Video Forge project a perpetual, worldwide, non-exclusive, royalty-free, irrevocable copyright license to reproduce, prepare derivative works, publicly display, publicly perform, sublicense, and distribute your contribution under the Apache License 2.0.
3. **Patent Grant**: You grant a patent license for any patents necessarily infringed by your contribution.
4. **No Conflicts**: The contribution does not violate any third-party rights (copyright, patent, trade secret, etc.).
5. **Employer Rights**: If employed, you have permission from your employer to make this contribution, or you own the rights.

This follows the **"inbound=outbound"** model: the contribution is made under the same license as the project (Apache 2.0). No separate Contributor License Agreement (CLA) signing is required beyond the DCO sign-off described below.

## 2. Developer Certificate of Origin (DCO)

All commits must be signed off per the Developer Certificate of Origin (DCO 1.1):

```
Signed-off-by: Your Name <your.email@example.com>
```

Use `git commit -s` to add the sign-off automatically.

By signing off, you certify that:
- (a) The contribution was created by you and you have the right to submit it under the open source license.
- (b) The contribution is based on previous work covered under an appropriate open source license and you have the right to submit it.
- (c) The contribution was provided to you by someone who certified (a) or (b) and you have not modified it.
- (d) You understand and agree that the contribution is public and will be maintained under the project's license.

The DCO sign-off is the **sole required contributor certification** for Community Edition contributions. No additional CLA document or click-through is required.

## 3. Contribution Process

### 3.1 Before You Start

1. Check existing issues and PRs for related work
2. For significant changes, open an issue first to discuss approach
3. Ensure you can comply with DCO requirements

### 3.2 Making Changes

1. Fork the repository
2. Create a feature branch from `main`
3. Make focused, atomic commits
4. Write clear commit messages (see below)
5. Run tests locally before pushing
6. Ensure CI passes

### 3.3 Commit Message Format

```
<type>(<scope>): <subject>

<body>

<footer>
```

**Types**: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`, `perf`, `security`

**Example**:
```
fix(narration): pin libc6 version to 2.41-12+deb13u6

Updates the narration worker Dockerfile to use the security-patched
libc6 version from Debian Trixie snapshot 20261205. This resolves
CVE-2026-136270.

Closes #102
```

### 3.4 Pull Request Requirements

- Clear title and description
- Links to related issues
- All CI checks passing
- No merge conflicts with `main`
- Updated documentation if behavior changes
- Tests for new functionality

## 4. Code Standards

### 4.1 Python (Backend)

- **Formatter**: Ruff (configured in `pyproject.toml`)
- **Type checker**: mypy (strict mode for new code)
- **Line length**: 100 characters
- **Python version**: 3.12+

Run locally:
```bash
python -m ruff check app tests alembic scripts
python -m ruff format app tests alembic scripts
python -m mypy app
python -m pytest tests/ -q
```

### 4.2 TypeScript/React (Frontend)

- **Formatter**: Prettier (via `npm run format`)
- **Type checker**: TypeScript strict mode (`npm run typecheck`)
- **Linter**: ESLint (`npm run lint`)
- **Tests**: Vitest (`npm test`)

Run locally:
```bash
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

### 4.3 Shell Scripts

- **Shebang**: `#!/bin/bash`
- **Strict mode**: `set -euo pipefail` (or `set -eu` for simpler scripts)
- **ShellCheck**: `shellcheck script.sh` (recommended)
- **Quoting**: Quote all variables (`"$var"`)

### 4.4 Dockerfiles

- Use `docker/dockerfile:1` syntax
- Pin base images by digest (`@sha256:...`)
- Pin package versions (`pkg=version`)
- Use multi-stage builds
- Run as non-root user
- Drop all capabilities

## 5. Testing Requirements

### 5.1 Unit Tests

- All new functions/modules must have unit tests
- Target: >80% coverage for new code
- Run: `python -m pytest tests/ -q`

### 5.2 Integration Tests

- DB/Redis-dependent tests require `APP_ENV=test`
- Use isolated test databases
- Mark with `@pytest.mark.integration` if needed

### 5.3 Security Tests

- Narration security gate must pass
- Dependency lock validation must pass
- Trivy scans for new images

### 5.4 Desktop Tests

- Frontend: `npm test` in `frontend/`
- Electron: `npm run test:electron` (if configured)

## 6. Security Contributions

### 6.1 Vulnerability Reporting

**Do not file public issues for security vulnerabilities.**

Report privately to: security@oju-video-forge.internal

Include:
- Description of vulnerability
- Steps to reproduce
- Impact assessment
- Suggested fix (if any)

### 6.2 Security Fixes

- Fixes for CVEs in dependencies: update lockfiles, test, PR
- Fixes for application code: minimal change, regression test
- All security fixes go through normal PR process

## 7. Licensing of Contributions

All contributions to the Community Edition are licensed under **Apache License 2.0**.

- You retain copyright to your contributions
- You grant the project the license described in Section 1 (Apache 2.0 inbound=outbound)
- **Future dual-licensing of identical source code** (same code under both Apache 2.0 and proprietary terms) would require a separate contributor agreement granting sufficiently broad rights. This is **not** automatic and is not granted by the DCO or inbound=outbound alone.
- Contributions cannot be retroactively relicensed by you once accepted

## 8. Commercial Edition Contributions

Contributions intended for a future Commercial Edition (if any):
- Would be submitted to a separate private commercial repository (not yet established)
- Would be governed by a separate Contributor Agreement (not yet defined)
- Remain proprietary unless explicitly moved to Community Edition

**No Commercial Edition repository or agreement currently exists.** This section records the proposed approach for future consideration.

## 9. Review Process

1. **Automated checks**: CI runs on every PR
2. **Code review**: At least one maintainer approval required
3. **Security review**: Required for auth, crypto, data handling changes
4. **Merge**: Squash and merge to `main` after approval

## 10. Release Process

Releases are managed by maintainers:
1. Version bump in `pyproject.toml` / `frontend/package.json`
2. Changelog generation
3. Git tag (`vX.Y.Z`)
4. GitHub Release with artifacts
5. Docker images pushed to GHCR
6. Desktop installers published

## 11. Code of Conduct

All contributors must follow the project Code of Conduct (to be established). Violations may result in PR rejection or contributor removal.

## 12. Questions

For contribution questions:
- Open a GitHub Discussion
- Email: contribute@oju-video-forge.internal

---
DRAFT — NOT APPROVED — NOT EFFECTIVE