#!/bin/bash
# Emits exact `pkg=version` pin arguments for apt-get install.
#
# apt version specifiers are not exact pins: `1.16.6-0+deb13u1` also matches
# `1.16.6-0+deb12u9`, so apt resolves to whatever highest candidate the policy
# sees. That is how a first remediation attempt silently rolled a chain of
# transitive packages (OpenSSL 3.5.9, libzstd 1.5.7+dfsg-1, the ffmpeg 7.1.6
# chain) backwards from their installed versions. This helper prints one
# `name=version` argument per line from the installed package, in the order
# requested; the caller feeds those to apt-get, which then fails closed if an
# exact target is unavailable.
#
# usage: narration_apt_pins <package> [<package> ...]
set -eu
for target in "$@"; do
    version="$(dpkg-query -W -f='${Version}' "$target")" || {
        echo "FAIL: $target is not installed, so it cannot be pinned exactly" >&2
        exit 1
    }
    printf '%s=%s\n' "$target" "$version"
done
