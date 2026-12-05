#!/bin/sh
# Read-only reachability probe for the narration worker. Writes nothing outside
# /tmp. Answers: does the vulnerable util-linux / libacl1 / x11 / perl code exist
# in this image, is it LINKED by the binaries that run, and is any of it reachable
# from the worker's process surface?
set -eu

echo "== does a libmount/libacl consumer exist in the image? =="
if command -v dpkg >/dev/null 2>&1; then
  echo "-- packages with an RPATH/RUNPATH or DT_NEEDED on libmount (rpm-like query):"
  for so in $(find /usr/lib -name 'libmount.so*' 2>/dev/null | head -2); do
    echo "   lib: $so"; ldd "$so" 2>/dev/null | sed 's/^/     /'
  done
fi

echo "== who links libmount? (only glib does in this image) =="
for so in $(find /usr/lib -name 'libglib-2.0.so*' 2>/dev/null | head -1); do
  echo "   glib: $so"; ldd "$so" 2>/dev/null | grep -E 'mount|blkid|uuid' | sed 's/^/     /'
done

echo "== does ffmpeg link libmount/libacl/libX11? =="
ldd /usr/local/bin/ffmpeg 2>/dev/null | grep -Ei 'mount|blkid|uuid|acl|x11|perl|sndfile' || echo "   (none)"

echo "== does espeak-ng link libsndfile/libpulse/libX11? =="
ldd "$(command -v espeak-ng)" 2>/dev/null | grep -Ei 'sndfile|pulse|pcaudio|x11|mount' || echo "   (none)"

echo "== can the worker (uid 10001) open the vulnerable device paths? =="
id
for dev in /dev/loop0 /dev/loop7; do
  if [ -e "$dev" ]; then echo "   $dev present"; else echo "   $dev absent"; fi
done
echo "-- is the mount(2) syscall reachable without CAP_SYS_ADMIN?"
grep -E 'Cap(Eff|Bnd|Prm)' /proc/self/status | sed 's/^/   /'

echo "== perl interpreter present and runnable by the worker? =="
if command -v perl >/dev/null 2>&1; then echo "   perl: $(command -v perl)"; else echo "   perl: absent"; fi

echo "== python ssl / curses / soundfile in this image =="
python - <<'PY'
import importlib
for name in ("ssl", "curses", "soundfile"):
    try:
        importlib.import_module(name)
        print(f"   {name}: OK")
    except Exception as exc:  # pragma: no cover - evidence only
        print(f"   {name}: FAIL {exc!r}")
PY

echo "== ffmpeg / ffprobe / espeak-ng versions =="
/usr/local/bin/ffmpeg -hide_banner -version 2>/dev/null | head -1 || true
/usr/local/bin/ffprobe -hide_banner -version 2>/dev/null | head -1 || true
espeak-ng --version 2>/dev/null | head -1 || true
