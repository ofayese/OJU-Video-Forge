#!/bin/sh
# Read-only probe: which of the residual HIGH findings are fixable from the
# supported Debian trixie repositories as of 2026-12-02? Nothing is installed
# permanently; this reports candidate versions with `apt-get -s` (simulate).
set -eu
apt-get update -qq >/dev/null 2>&1
echo "== candidate versions in the trixie archive =="
for p in openssl libssl3t64 openssl-provider-legacy libexpat1 libsqlite3-0 \
         libsystemd0 libudev1 libx11-6 libx11-data libx11-xcb1 ncurses-base \
         libtinfo6 libncursesw6 libsndfile1 libacl1 perl-base util-linux; do
  cand=$(apt-cache policy "$p" 2>/dev/null | awk '/Candidate:/{print $2}')
  inst=$(dpkg-query -W -f='${Version}' "$p" 2>/dev/null || echo "(not installed)")
  echo "$p installed=$inst candidate=$cand"
done

echo "== would an upgrade change anything? =="
apt-get -s -y --no-install-recommends upgrade 2>/dev/null \
  | grep -E '^(Inst|Conf) ' | head -40 || true

echo "== effective trixie source list =="
cat /etc/apt/sources.list.d/*.sources 2>/dev/null || cat /etc/apt/sources.list 2>/dev/null || true
