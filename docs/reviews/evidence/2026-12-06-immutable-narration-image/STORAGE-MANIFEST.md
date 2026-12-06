# Immutable Artifact Storage Manifest

## Storage location

| Field | Value |
|-------|-------|
| Path | `deployments/artifacts/ovf-narration-canonical-20261206.tar` |
| SHA-256 | `sha256:1b1d648e6cf9efc9d1879c95e26e228a4b71ec54e3afa8f769c84fd8b879a99b` |
| Size | 2,162,227,200 bytes |
| Format | Docker OCI layout tar |

## Retrieval verification

The artifact can be retrieved and verified by its content digests:

1. **Load into Docker**: `docker load --input deployments/artifacts/ovf-narration-canonical-20261206.tar`
2. **Verify config digest**: `docker inspect <image> --format '{{json .Config}}' | sha256sum` → should match `sha256:b3b2cbd8c69c62b3f639b0255f8aaf912a04a3cbf216ae40e151d6496f0f14e4`
3. **Verify OCI manifest digest**: Extract `index.json` → top blob → manifest → digest → should match `sha256:ce5b511a594c52dda58d12f3bedc1b0f033dadfcd53dfbc091103a80d5eca6e5`
4. **Verify layer diff_ids**: Extract manifest → layers → digest list → should match the 15 layer digests in BUILD-PROVENANCE.md

## CI retrieval

The CI workflow (`.github/workflows/ci-security.yml`) should pull this artifact from a content-addressed registry by digest rather than building fresh. The artifact is ready to be pushed to `ghcr.io/ofayese/oju-video-forge-narration` by the owner using `docker push`. CI would then pull with `docker pull ghcr.io/ofayese/oju-video-forge-narration@sha256:<manifest-digest>`.

Until the artifact is pushed to a registry, CI falls back to building from source with `scripts/reproducible_image.py` normalization (which produces the same config digest when the build environment is identical).
