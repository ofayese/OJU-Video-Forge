# CI Installation Hardening Proposal — Pinned Release Binaries

Status: **IMPLEMENTED on `fix/ci-security-remediation` (2026-12-02).** The workflow
`.github/workflows/ci-security.yml` now installs gitleaks and syft from pinned
release archives verified against committed SHA-256 literals, with architecture
detection (x86_64/amd64 and aarch64/arm64). `setup-go` was removed from this job.
The implementation follows the proposal below; the recommendation section is kept
as the decision record.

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

## Implementation record (2026-12-02)

The follow-up was implemented on branch `fix/ci-security-remediation`. The step
`Install pinned, checksum-verified scanners` in
`.github/workflows/ci-security.yml`:

- pins `GITLEAKS_VERSION=8.30.1` and `SYFT_VERSION=1.57.0`;
- selects the asset by `uname -m` (x86_64 -> `linux_x64`/`linux_amd64`,
  aarch64 -> `linux_arm64`), failing loudly on any other architecture;
- verifies each archive with `sha256sum -c` against a literal committed in the
  workflow before `tar -xzf`;
- downloads into a `mktemp -d` that is removed on exit, so nothing unverified is
  cached between runs;
- runs `gitleaks version` and `syft version` so a broken install fails visibly.

Committed digests (re-confirmed 2026-12-02 from the release checksum lists):

| Asset | SHA-256 |
| --- | --- |
| `gitleaks_8.30.1_linux_x64.tar.gz` | `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb` |
| `gitleaks_8.30.1_linux_arm64.tar.gz` | `e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080` |
| `syft_1.57.0_linux_amd64.tar.gz` | `9c077a7d43029b3b13e98a8db720661e700c4d58db6352153a06395ae4a2a704` |
| `syft_1.57.0_linux_arm64.tar.gz` | `410cbfa0ae0f63246bc0057843760b1de2833cd23919e025e368fd7681308cdb` |

Upgrade procedure: bump the `*_VERSION` variable, replace the matching digest
from the new release's published checksum list, and open a PR. A version bump
without a digest change fails the `sha256sum -c` gate, which is the intended
behaviour.

## Trust-model validation (2026-12-02)

Independently re-checked on the ERE host. Evidence:
`docs/reviews/evidence/2026-12-02-gitleaks-allowlist/installer-trust-validation.json`
and `installer-negative-probe.sh`.

### What was verified

- **Pinned versions** — `GITLEAKS_VERSION=8.30.1`, `SYFT_VERSION=1.57.0`; no
  floating tag, no `go install`.
- **Download source** — `https://github.com/<org>/<repo>/releases/download/...`,
  the publishers' own release pages.
- **Committed digests are correct** — the published `*_checksums.txt` for both
  releases contain the four digests committed in `ci-security.yml`, byte for
  byte. The syft amd64 archive was downloaded and hashed locally:
  31,424,471 B, SHA-256 `9c077a7d…a2a704`, matching the committed literal.
- **Fail-closed behaviour** — `installer-negative-probe.sh` proves a mismatched
  digest, a missing asset (curl exit 22 on 404), and an unsupported architecture
  each abort the step; there is no unverified fallback.
- **No cache bypass** — archives land in `mktemp -d` and are removed by `trap`;
  nothing survives to a later run.
- **Updates are intentional** — the version variable and the digest literal
  must change together or `sha256sum -c` fails.

### Where download integrity stops and authenticity begins

A SHA-256 literal committed in this repository proves **what bytes** were
intended. It does not, by itself, prove **who published** them: if a release
page were compromised, the checksum fetched from that same page would match a
malicious archive. The two tools differ here:

| Tool | Release immutable | Sigstore / provenance | Authenticity |
| --- | --- | --- | --- |
| gitleaks 8.30.1 | **no** (`immutable=false`) | **none** | checksum-only, against a mutable release |
| syft 1.57.0 | **yes** (`immutable=true`) | signed checksum file | verified |

For syft the checksum file is Sigstore-signed and the signature was checked:

```
cosign verify-blob syft_checksums.txt \
  --bundle syft_1.57.0_checksums.txt.sigstore.json \
  --certificate-identity-regexp '^https://github\.com/anchore/syft/' \
  --certificate-oidc-issuer 'https://token.actions.githubusercontent.com'
# Verified OK
```

The signed file contains the committed amd64/arm64 digests, so for syft the
chain is authenticated end to end (publisher identity → signed digest →
committed digest → archive). gitleaks offers no Sigstore asset and its release
is not immutable, so for gitleaks the model remains checksum-only.

### Recommended owner decision

`OWNER_APPROVAL_REQUIRED`. Options:

1. **Adopt as-is** and accept explicitly that gitleaks authenticity rests on a
   mutable release plus a same-origin checksum.
2. **Adopt plus harden** — add a `cosign verify-blob` step for syft (v3.0.2 or
   newer, which parses the current Sigstore bundle; v2.4.1 does not), and either
   pin gitleaks by artifact digest from a source that supports immutability, or
   record gitleaks as an accepted authenticity gap.

This proposal is **not** an approval of either option.

## Closure-pass hardening (2026-12-02, later same day)

The earlier implementation verified a committed SHA-256 only. That proves *which
bytes were intended*; it does not bind them to the publisher. This pass adds the
strongest check each publisher actually supports, verified live against the
GitHub API on 2026-12-02.

### What each publisher offers (verified, not assumed)

| Tool | Release `immutable` | Signed checksum | Build-provenance attestation | What we now enforce |
| --- | --- | --- | --- | --- |
| gitleaks 8.30.1 | **`false`** | none | none | asset `digest` recorded by GitHub API == committed SHA-256 |
| syft 1.57.0 | **`true`** | Sigstore bundle on `syft_1.57.0_checksums.txt` | **yes** — GitHub attestation, signed subject digest == committed | `immutable == true` **and** `gh api .../attestations/sha256:<digest>` yields a signed DSSE subject equal to the committed digest **and** recorded digest == committed **and** `sha256sum -c` |

- `gh api repos/gitleaks/gitleaks/releases/tags/v8.30.1 --jq .immutable` →
  `false`; every asset carries a `digest` (e.g.
  `sha256:551f6fc8…2470eb` == the committed literal).
- `gh api repos/anchore/syft/releases/tags/v1.57.0 --jq .immutable` → `true`.
- **Correction to the earlier draft:** the syft attestation is **not** signed by an
  anchore workflow. Its certificate is `CN=Attester,O=GitHub, Inc.`, issued by
  GitHub's Sigstore CA, and the predicate is `in-toto.io/attestation/release/v0.2`
  (the GitHub release attestation), not `slsa.dev/provenance/v1`. Therefore
  `gh attestation verify --repo anchore/syft` **cannot** succeed and is not used.
  What is enforced, and fails closed, is that GitHub holds an attestation for the
  exact sha256 whose signed DSSE `subject` names that same digest (the step's
  Python check prints `PASS: GitHub attestation covers syft sha256:<digest>`).
- `cosign` is not on the `ubuntu-24.04` runner image, so no cosign step is added.

### Negative tests (executed, see `tests/test_ci_scanner_install.py`)

The installer's real `run:` block is executed in a Linux container with stubbed
`gh`/`curl`/`sha256sum`/`tar`:

- wrong committed digest → fails ("does not match the recorded release asset digest");
- mutable syft release → fails ("not immutable");
- attestation present but signed subject is a different digest → fails
  ("no GitHub attestation subject matches");
- missing recorded digest → fails ("no recorded digest");
- control: correct digests + immutable + attested → succeeds.

### Residual owner decision

For **gitleaks** there is no publisher signature and the release is not
`immutable`. GitHub's recorded per-asset `digest` (which is where the committed
literal comes from) is the strongest anchor available, but it is still
same-origin. This remains `OWNER_APPROVAL_REQUIRED`: either accept the
checksum+recorded-digest model, or move to a distribution that provides
immutability (e.g. a signed package repository) in a follow-up. The agent does
**not** mark the installer approved.
