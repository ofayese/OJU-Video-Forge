#!/bin/bash
# Asserts the three security upgrades took effect and nothing else moved.
#
# Upgrades to security packages can propagate to a small, data-determined
# dependency closure (`depends`/`recommends`): for libdbus-1-3 that is only the
# already-installed libbsd0, which keeps its version. This checks every other
# installed package is byte-for-byte the version it was before the upgrade.
#
# usage: narration_assert_security_upgrade <before-inventory> <after-inventory>
# Inventory lines are "name|version" (see narration_package_inventory.sh).
# Only these three changes are accepted; anything else fails the build.
set -eu
before="$1"
after="$2"
expected="$(printf '%s\n' \
    'libc-bin=2.41-12+deb13u5 -> 2.41-12+deb13u6' \
    'libc6=2.41-12+deb13u5 -> 2.41-12+deb13u6' \
    'libdbus-1-3=1.16.2-2 -> 1.16.6-0+deb13u1' | LC_ALL=C sort)"
observed="$(awk -F'|' '
    NR == FNR { old[$1] = $2; next }
    ($1 in old) {
        if (old[$1] != $2) print $1 "=" old[$1] " -> " $2
        delete old[$1]
        next
    }
    { print $1 "=MISSING -> " $2 }
    END { for (name in old) print name "=" old[name] " -> MISSING" }
' "$before" "$after" | LC_ALL=C sort)"
if [ "$observed" != "$expected" ]; then
    printf 'observed:\n%s\nexpected:\n%s\n' "$observed" "$expected" >&2
    echo "FAIL: packages other than the three security fixes changed" >&2
    exit 1
fi
echo "PASS: only libc6, libc-bin and libdbus-1-3 changed"
