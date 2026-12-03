echo "=== who depends on libsqlite3-0 ==="
dpkg-query -W -f='${Package}\n' | while read p; do
  if dpkg -s "$p" 2>/dev/null | grep -q '^Depends:.*libsqlite3-0'; then
    echo "  $p"
  fi
done
echo "=== is _sqlite3 used by app/torch/etc? (import check) ==="
python - <<'PY'
import importlib
for mod in ("sqlite3",):
    try:
        importlib.import_module(mod)
        print(mod, "imports (stdlib present)")
    except Exception as exc:
        print(mod, "FAILED", exc)
PY
echo "=== files linking libsqlite3 ==="
for f in $(find /usr/lib/x86_64-linux-gnu /usr/local/lib -name '*.so*' -type f 2>/dev/null); do
  ldd "$f" 2>/dev/null | grep -q libsqlite3 && echo "  $f"
done | head
echo "=== test removal simulation ==="
apt-get -s remove libsqlite3-0 2>&1 | grep -E '^(Remv|Inst|The following)' | head
