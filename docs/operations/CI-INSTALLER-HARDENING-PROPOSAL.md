# CI Installation Hardening Proposal — Pinned Release Binaries

Status: **PROPOSAL ONLY. Not implemented.** No workflow change accompanies this
document. It is recorded so the supply-chain implications can be reviewed before
any change is made.

## Problem

`security / secrets-sbom-containers` installs its two scanners by compiling them
from source on every run:

```yaml
- uses: actions/setup-go@... # go 1.26.8
  with: { go-version: "1.26.8", cache: false }
- run: |
    go install github.com/zricethezav/gitleaks/v8@v8.30.1
    go install github.com/anchore/syft/cmd/syft@v1.57.0
```

Observed cost on run `46742593498`: **154 s** for that step alone, on a job with
a 35-minute budget that also builds four Docker images, generates five SBOMs and
runs six Trivy scans. The job sits at roughly 25–30 minutes end to end.

Consequences:

1. **Timeout pressure.** The 35-minute ceiling is being approached. A slow
   runner or a cold module cache pushes the job over, which fails the whole
   security job for reasons unrelated to the repository's content.
2. **Supply-chain surface.** `go install module@version` resolves the module
   graph and transitive requirements at run time. The version pins the module,
   but the checksum database (`sum.golang.org`) is the only integrity gate, and
   `cache: false` means nothing is reused between runs.
3. **Non-reproducibility.** Two runs of the same commit can compile against
   different transitive states if a module is re-tagged or the checksum DB is
   unreachable (in which case the build fails, or with `GOFLAGS=-insecure` would
   not — a flag nobody should add).

## Proposal

Download the pinned release archives and verify a published SHA-256 before
extracting.

```yaml
- name: Install pinned scanners
  run: |
    set -euo pipefail
    install_scanner() {
      local repo="$1" tag="$2" asset="$3" sums="$4" binary="$5"
      local base="https://github.com/${repo}/releases/download/${tag}"
      curl -fsSL --retry 3 -o "/tmp/${asset}" "${base}/${asset}"
      curl -fsSL --retry 3 -o "/tmp/${sums}" "${base}/${sums}"
      # Verify against the committed expectation, not the downloaded list alone.
      expected="${6}"
      actual=$(sha256sum "/tmp/${asset}" | cut -d' ' -f1)
      [ "${actual}" = "${expected}" ] || { echo "checksum mismatch for ${asset}" >&2; exit 1; }
      tar -xzf "/tmp/${asset}" -C /tmp "${binary}"
      install -m 0755 "/tmp/${binary}" "${HOME}/.local/bin/${binary}"
    }
    install_scanner gitleaks/gitleaks v8.30.1 \
      gitleaks_8.30.1_linux_x64.tar.gz gitleaks_8.30.1_checksums.txt gitleaks \
      551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
```

`setup-go` then becomes unnecessary for this job unless something else needs it.

## Verified availability (queried 2026-12-01 via the GitHub release API)

| Project | Tag | Asset | Size | Published digest |
| --- | --- | --- | --- | --- |
| gitleaks | `v8.30.1` | `gitleaks_8.30.1_linux_x64.tar.gz` | 8,230,402 B | `sha256:551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb` |
| syft | `v1.57.0` | `syft_1.57.0_linux_amd64.tar.gz` | 31,424,471 B | `sha256:9c077a7d43029b3b13e98a8db720661e700c4d58db6352153a06395ae4a2a704` |

Both releases also publish a per-release checksum list
(`gitleaks_8.30.1_checksums.txt`, `syft_1.57.0_checksums.txt`) covering every
asset. syft additionally publishes Sigstore material, which would allow
`cosign verify-blob --certificate-identity-regexp '^https://github\.com/anchore/syft/'`.

> The digests above were read from the release API on 2026-12-01. Re-confirm and
> commit them as literals at implementation time; this table is evidence that
> checksums are published, not the source of truth to copy from.

## Supply-chain comparison

| Property                          | `go install` (today) | Pinned archive (proposed)                |
| --------------------------------- | -------------------- | ---------------------------------------- |
| Version pinning                   | module version       | exact file                               |
| Integrity check                   | Go checksum DB       | published SHA-256, committed expectation |
| Transitive resolution at run time | yes                  | none                                     |
| Reproducible byte-for-byte        | no                   | yes                                      |
| Provenance                        | checksum DB          | Sigstore (syft)                          |
| Observed cost                     | 154 s                | ~5 s                                     |

## Risks introduced, and mitigations

1. **Trust shifts to the release publisher.** Mitigated by: verifying a checksum
   that is _committed in this repository_ rather than fetched alongside the
   artefact, so a compromised release page cannot supply a matching pair. The
   downloaded checksum list is fetched for auditability; the comparison that
   gates extraction is against the committed literal.
2. **New dependency on `curl` + `sha256sum`.** Both are present on
   `ubuntu-latest`; no install needed.
3. **Asset-name drift across versions.** Mitigated by the version being pinned;
   a rename breaks the build loudly rather than silently.
4. **Loss of `go install`'s automatic CGO/arch handling.** The archives are
   prebuilt for linux/amd64, which is what the runner is. A future arm64 runner
   would need the `_arm64` asset.

## Recommendation

Adopt, but **not in this repair**. Two reasons:

- This PR's scope is the evidence pipeline; changing the installer mid-repair
  would confound the diagnosis if CI then failed.
- The change deserves its own review, because it moves the integrity anchor from
  the Go checksum database to committed hashes in this repository. That is a
  security decision, not a CI convenience.

Suggested follow-up: a dedicated PR titled
`ci(security): install scanners from pinned, hash-verified release archives`,
with the digest literals committed and a test asserting the workflow contains a
`sha256sum -c` before any `tar -xzf`.
