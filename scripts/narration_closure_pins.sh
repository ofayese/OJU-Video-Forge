#!/bin/bash
# Emits one exact `name=version` pin per installed package in the given
# closure, in locale-independent order. Feeds an apt-get install that can only
# be satisfied with the version the invoking image already carries.
set -eu
for package in "$@"; do
    version="$(dpkg-query -W -f='${Version}' "$package")" || {
        echo "FAIL: $package is not installed" >&2
        exit 1
    }
    printf '%s=%s\n' "$package" "$version"
done | LC_ALL=C sort
