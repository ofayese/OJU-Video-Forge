echo "=== actual libacl files/sonames ==="
dpkg -L libacl1
echo "=== soname ==="
objdump -p /usr/lib/x86_64-linux-gnu/libacl.so.1 2>/dev/null | grep SONAME
echo "=== probe for the WRONG soname (prior register used this) ==="
dpkg -S libacl.so.2 2>&1 || echo "(not owned - correct: that soname does not exist)"
echo "=== probe for the CORRECT soname ==="
dpkg -S /usr/lib/x86_64-linux-gnu/libacl.so.1 2>&1
echo "=== which processes link it: full inventory ==="
for f in $(find /usr/bin /usr/sbin /bin /sbin /usr/local/bin -maxdepth 1 -type f 2>/dev/null); do
  ldd "$f" 2>/dev/null | grep -q 'libacl.so.1' && echo "BIN  $f"
done
for f in $(find /usr/lib/x86_64-linux-gnu -name '*.so*' -type f 2>/dev/null); do
  ldd "$f" 2>/dev/null | grep -q 'libacl.so.1' && echo "LIB  $f"
done
echo "=== is libacl in the worker's python import path? ==="
python -c "import posix1e" 2>&1 | tail -1
python -c "import os;print('xattr ops:',hasattr(os,'getxattr'))"
