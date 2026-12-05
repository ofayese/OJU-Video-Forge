#!/bin/sh
# Read-only: is acl/attr (and the extended-attribute syscalls libacl wraps) used
# anywhere in this image's Python runtime or by the binaries it links?
set -u
echo "== python site-packages importing acl/posix1e =="
grep -rlE "import (acl|posix1e)|from (acl|posix1e)" /usr/local/lib/python3.12 2>/dev/null | head -5 || true
echo "== binaries referencing libacl symbols (acl_get_file/getxattr) =="
for exe in /usr/local/bin/ffmpeg /usr/local/bin/ffprobe /usr/bin/espeak-ng /usr/local/bin/python3.12; do
  [ -x "$exe" ] || continue
  if ldd "$exe" 2>/dev/null | grep -q libacl; then echo "   $exe LINKS libacl"; fi
done
echo "== shared libs that link libacl =="
command -v readelf >/dev/null 2>&1 || { echo "FAIL: readelf is required to inspect shared-library dependencies" >&2; exit 1; }
for so in $(find /usr/lib /usr/local/lib -name '*.so*' 2>/dev/null); do
  if readelf -d "$so" 2>/dev/null | grep -q 'libacl'; then echo "   $so"; fi
done | head -10
echo "== posix ACL syscalls available in python? =="
python /ev/libacl-python-probe.py

echo "== which installed package owns libacl.so.2 =="
dpkg -S libacl.so.2 2>/dev/null || echo "   (not owned by any package)"

echo "== is there an ACL-API consumer? (acl_get_file / acl_set_file symbols) =="
if command -v nm >/dev/null 2>&1; then
  hits=""
  for exe in /usr/local/bin/python3.12 /usr/bin/find /usr/bin/ls /usr/bin/cp; do
    [ -x "$exe" ] || continue
    if nm -D "$exe" 2>/dev/null | grep -qE 'acl_(get|set)_(file|fd)'; then
      hits="$hits   consumer: $exe\n"
    fi
  done
  if [ -n "$hits" ]; then printf '%b' "$hits"; else echo "   (no ACL-API consumer among worker executables)"; fi
else
  echo "   (nm not available)"
fi
