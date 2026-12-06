# Canonical Immutable Narration Image — Build Provenance

## Image identities (content-addressed)

| Identity | Value |
|----------|-------|
| OCI top-level digest | `sha256:027788d035eb278a4653633424f827bdaea2484f1bc862810fed89298dc45cf9` |
| OCI manifest digest | `sha256:ce5b511a594c52dda58d12f3bedc1b0f033dadfcd53dfbc091103a80d5eca6e5` |
| Configuration digest (Trivy ImageID) | `sha256:b3b2cbd8c69c62b3f639b0255f8aaf912a04a3cbf216ae40e151d6496f0f14e4` |
| Configuration size | 11362 bytes |
| Layer count | 15 |
| Architecture | amd64 |
| OS | linux |
| Created (normalized) | `1970-01-01T00:00:00Z` |

## Build provenance

| Field | Value |
|-------|-------|
| Dockerfile | `services/narration/Dockerfile.ffmpeg-hardened` |
| Base image | `python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` |
| FFmpeg version | 7.1.5 (SHA-256 `de668509caf9e35e3cd162473441fdb29538c6d96ed080292b3cf9e6fc5d558f`) |
| FFmpeg config | `--disable-everything --disable-network --enable-protocol=file,pipe` (minimal, no network) |
| OCI revision | `15cc2b7` |
| OCI version | `0.1.0` |
| Apt snapshot | `20261205T000000Z` (pinned for reproducibility) |
| OpenSSL | `3.5.10-1~deb13u1` (pinned, remediated from 3.5.9) |
| Build command | `docker build --pull --no-cache --build-arg OCI_REVISION=15cc2b7 --file services/narration/Dockerfile.ffmpeg-hardened .` |
| Post-processing | `scripts/reproducible_image.py` (resets config `created`, history `created`, layer file mtimes to epoch) |

## Storage

| Field | Value |
|-------|-------|
| Artifact path | `deployments/artifacts/ovf-narration-canonical-20261206.tar` |
| Artifact SHA-256 | `sha256:1b1d648e6cf9efc9d1879c95e26e228a4b71ec54e3afa8f769c84fd8b879a99b` |
| Artifact size | 2,162,227,200 bytes |
| Format | Docker OCI layout tar (compatible with `docker load`, `docker save`, Trivy `--input`) |
| Retrieved by | Content digest (OCI manifest/config), not mutable tag |

## Vulnerability scan evidence

| Field | Value |
|-------|-------|
| Scanner | Trivy 0.76.2 (`aquasec/trivy:0.76.2`) |
| Scan target | Canonical normalized image (config digest `b3b2cbd8...`) |
| HIGH findings | 50 |
| CRITICAL findings | 0 |
| Total findings (all severities) | 232 |
| Scan report | `C:\Users\akoso\AppData\Local\Temp\kilo\canonical.trivy.json` |
| All HIGH findings fixed | none (no FixedVersion available) |
| Exception draft | `docs/reviews/security-exceptions-pending.yaml` (50 findings, DRAFT, unsigned) |

## Layer diff_ids (content identity)

1. `sha256:316553e5171d051e3cad83210856b6da8af8b21909e88d733270916185f7f5fa` (81,254,400 bytes)
2. `sha256:0a8215e452e26b67cc5f45ddbfbafb5435f8ccca539173062499bc6235f35785` (4,116,480 bytes)
3. `sha256:4444f5d210984dfa6c6d5101df9848efa1b82c813756c6385ebd42f10d5b183e` (38,164,480 bytes)
4. `sha256:f97705cb7a589304aa5af6b92a7547caf7476be9e50da143b31c4b2cc789310a` (10,240 bytes)
5. `sha256:c5312dca10880f3b415293e8ee1d826ed6145f4317cf6e92d2bb591697d07905` (10,240 bytes)
6. `sha256:6ee77fe5a3cbc557972b7a3e0a711882b8ad4c565bb5015fdddbb5d17e0e0135` (10,240 bytes)
7. `sha256:95b63a1432692ed3a39cb08975e8c7f593cdfb52ab615dd934314f9056f37320` (65,454,080 bytes)
8. `sha256:46daca1c87b23d71f472ccdee1ab903abaf6166e81f1b6a82e99acfbc5f5948a` (7,198,720 bytes)
9. `sha256:1c7896c08d2eda6dbc43a7d65500a3dd92870d01e11dd28440cdc2ef90a8ccd3` (7,055,360 bytes)
10. `sha256:1ed0801d7c123cf6c21ace15113ab05ee0686f662fd86ebb5e37a3ea776682b1` (10,240 bytes)
11. `sha256:4b527e136f787fb53c42e1f01c54b70cdd7f172f123e89f99f1450b95b52ff02` (153,600 bytes)
12. `sha256:20ec76abec86c942a0168be7bcafd0bf2a0e7d9fb9be9768a4d61f93855360fc` (550,348,800 bytes)
13. `sha256:73d3932308039444f1db3e14c8fba02bf7aad37255527eef6cb903f3318d84b9` (163,840 bytes)
14. `sha256:5ba60789b80ead8f2142bafea9bc3baba22e80c7f59a7ac10e8fb9c020e1adc3` (1,407,549,440 bytes)
15. `sha256:dd3ad2615d14c965586a5a6e62c084d572875c9242ea6a0767dee86ef050a2c2` (696,320 bytes)
