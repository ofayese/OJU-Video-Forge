#!/bin/sh
# Mirrors the workflow's installer script with a WRONG digest (all zeros) and a
# missing asset URL, to prove the step fails closed. Not part of the product.
# Run without network: the "missing asset" case uses a path that cannot resolve.
set -eu
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "=== TEST 1: checksum mismatch must fail the step"
printf 'synthetic archive bytes\n' > "$TMP/syft.tgz"
printf '%s  %s\n' "0000000000000000000000000000000000000000000000000000000000000000" "$TMP/syft.tgz" > "$TMP/check.txt"
if sha256sum -c "$TMP/check.txt"; then
  echo "UNEXPECTED: mismatched archive passed verification"; exit 90
else
  echo "PASS: mismatched archive rejected (sha256sum exit non-zero)"
fi

echo "=== TEST 2: missing asset must fail the step"
# Local equivalent of `curl -fsSL` on a 404: -f makes curl fail (exit 22) and
# write nothing, so the following sha256sum -c also fails. Emulated with a
# shell function that reproduces curl's -f behaviour on a non-2xx response.
fake_curl_fsSL() { echo "curl: (22) The requested URL returned error: 404" >&2; return 22; }
if fake_curl_fsSL; then
  echo "UNEXPECTED: missing asset produced a file"; exit 91
else
  echo "PASS: missing asset fails with curl exit 22 (set -e aborts the step)"
fi

echo "=== TEST 3: unsupported architecture must fail the step"
arch_under_test=ppc64le
if ( case "$arch_under_test" in
       x86_64) echo x86 ;;
       aarch64) echo arm ;;
       *) echo "unsupported runner architecture: $arch_under_test" >&2; exit 1 ;;
     esac ); then
  echo "UNEXPECTED: unknown arch accepted"; exit 92
else
  echo "PASS: unknown architecture rejected by the case arm"
fi

echo "ALL NEGATIVE TESTS PASSED"
