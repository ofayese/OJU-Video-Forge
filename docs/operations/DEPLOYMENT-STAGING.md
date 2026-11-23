# Deployment staging - canonical location and transition procedure

**Status:** staging migrated and validated 2026-11-23. **Nothing deployed.**
**Checkpoint:** `2d0073f351cfe4b2fe1b79f550c93b9538f3f27d`

## 1. Canonical location

Deployment staging does **not** belong in the Git checkout.

```
C:\ProgramData\OJU Video Forge\deployments\2026-11-23-checkpoint-2d0073f\
    scripts\      portable deploy/rollback driver, capture and comparison tools
    compose\      canonical file list + deploy and rollback overlays
    evidence\     build provenance, running config, sanitized captures, inventories
    quarantine\   credential-bearing originals (restricted ACL)
```

`C:\Users\akoso\src\OJU-Video-Forge\.tmp_deploy\` is scratch. It is git-ignored
(`.tmp_deploy/`) precisely because it accumulated credential-bearing `docker inspect`
dumps. Do not stage new deployment work there.

## 2. Access control

`scripts`, `compose`, `evidence` and `quarantine` carry an explicit DACL: inheritance
disabled, **Administrators** + **SYSTEM** only. `quarantine` additionally must be
reachable by the deployment service identity when one is designated.

Users/Authenticated Users/Everyone are **not** granted. Verify with:

```powershell
icacls "C:\ProgramData\OJU Video Forge\deployments\2026-11-23-checkpoint-2d0073f\quarantine"
```

If an elevated operator later replaces the operator-SID grant with a dedicated service
identity, that is the only change needed; no file contents move.

## 3. Portable paths (no hard-coded staging directory)

`scripts\oju-app-deploy.ps1` resolves every path from parameters or environment:

| Variable              | Meaning             | Default              |
| --------------------- | ------------------- | -------------------- |
| `OJU_REPO_ROOT`       | repository checkout | required             |
| `OJU_DEPLOYMENT_ROOT` | this staging tree   | parent of the script |
| `OJU_ENV_FILE`        | compose env file    | `<repo>\.env`        |

The compose file list is **data**, read from
`compose\compose.canonical-20261123.files` - not baked into the script.

## 4. Canonical composition (why three files, not five)

The running `api`, `dispatcher` and `render-worker` were recreated from
`.tmp_deploy\compose.redeploy-20261121.yaml`, a file that **no longer exists**. Their
compose label still points at it.

Every observable property of the live containers is reproduced by:

```
compose.yaml  compose.dev.yaml  compose.ollama.yaml
```

`compose.gpu.yaml` is deliberately **excluded**. It sets
`render-worker: command: rq worker video gpu` plus `COMFYUI_ENABLED`/`WAN_NODE_MAPPING`,
which the live containers do not have. Including it changes worker queue membership from
`video` to `video,gpu`.

## 5. Known deviation: cleared entrypoint (pre-existing)

The live `dispatcher` and `render-worker` run with `Config.Entrypoint = null`, i.e. they
were created with `entrypoint: []`. The images declare
`ENTRYPOINT ["/entrypoint.sh"]`, which is what drops privileges to uid 10001 via gosu.
With the entrypoint cleared, `python -m app.worker` / `python -m app.dispatcher` start as
root.

`api` is unaffected: its container kept the image entrypoint and does run as uid 10001.

This is a **security regression in the current running state**, not a staging defect. It
was not introduced by this work and is not repaired here (repairing it requires recreating
containers, which is out of scope). The transition procedure below resolves it.

## 6. Transition procedure (requires separate authorisation)

```powershell
$env:OJU_REPO_ROOT         = 'C:\Users\akoso\src\OJU-Video-Forge'
$env:OJU_DEPLOYMENT_ROOT   = 'C:\ProgramData\OJU Video Forge\deployments\2026-11-23-checkpoint-2d0073f'

# 1. Dry run: render desired state and diff against recorded running state.
powershell -File $env:OJU_DEPLOYMENT_ROOT\scripts\oju-app-deploy.ps1 -Action plan
powershell -File $env:OJU_DEPLOYMENT_ROOT\scripts\compare_desired_vs_running.ps1 `
    -StagingRoot $env:OJU_DEPLOYMENT_ROOT -RepositoryRoot $env:OJU_REPO_ROOT

# 2. Deploy (only under owner authorisation) - replaces THREE services, never deps.
docker compose --env-file $env:OJU_REPO_ROOT\.env `
  -f compose.yaml -f compose.dev.yaml -f compose.ollama.yaml `
  -f "$env:OJU_DEPLOYMENT_ROOT\compose\compose.app-deploy-2d0073f.yaml" `
  up -d --no-deps --no-build --force-recreate api dispatcher render-worker

# 3. Rollback (any time) - same three services, pre-deployment digests.
docker compose --env-file $env:OJU_REPO_ROOT\.env `
  -f compose.yaml -f compose.dev.yaml -f compose.ollama.yaml `
  -f "$env:OJU_DEPLOYMENT_ROOT\compose\compose.app-rollback-20261123.yaml" `
  up -d --no-deps --no-build --force-recreate api dispatcher render-worker
```

### Label reconciliation

Recreating the containers rewrites
`com.docker.compose.project.config_files` to the file set actually used, replacing the
dangling `.tmp_deploy\compose.redeploy-20261121.yaml` reference. **Until then the labels
stay stale** - relocating YAML files does not update existing container metadata, and
Compose labels cannot be edited in place.

### Deciding the entrypoint question

The deploy overlay pins images only. Because the live containers carry
`entrypoint: []`, a recreate _without_ an explicit entrypoint restores the image
entrypoint and therefore the gosu privilege drop. That is the desired end state, but it
is a **behavioral change to running services** and must be an explicit, separately
authorised decision - it is not a side effect of a staging migration.

If preserving the (root-running) status quo is preferred for one release, add
`entrypoint: []` to the overlay and record that choice in the acceptance register.

## 7. Integrity

- `evidence\source-inventory.json` - origin: 60 files, path/bytes/SHA256.
- `evidence\destination-inventory.json` - the canonical tree.
- `evidence\reconciliation.json` - per-file SHA256 **and** byte-size match; a file count
  alone is not evidence.
- Files were **copied**, never moved; the source directory is intact.
