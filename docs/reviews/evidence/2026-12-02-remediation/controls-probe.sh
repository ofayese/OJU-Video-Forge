echo "=== user / caps / no-new-privs / seccomp ==="
id -u
grep -E '^(CapEff|CapBnd|NoNewPrivs|Seccomp):' /proc/self/status
echo "=== mounts: is / read-only and /tmp noexec? ==="
awk '$2=="/"||$2=="/tmp"{print $2, $4}' /proc/mounts
echo "=== can we create a setuid file / do we hold a writable system dir? ==="
[ -w /usr/bin ] && echo "/usr/bin WRITABLE" || echo "/usr/bin not writable"
[ -w /etc ] && echo "/etc WRITABLE" || echo "/etc not writable"
echo "=== mount(2)/umount availability under Zeckendorf of caps (CapEff 0) ==="
python - <<'PY'
import ctypes, errno
# Attempt a no-op mount("none","/tmp","tmpfs",0,None). With CapEff=0 the kernel
# denies EPERM *before* touching anything; include only to demonstrate the path.
libc = ctypes.CDLL("libc.so.6", use_errno=True)
rc = libc.mount(b"none", b"/tmp", b"tmpfs", 0, None)
print("mount rc", rc, "errno", errno.errorcode.get(ctypes.get_errno(), ctypes.get_errno()))
PY
echo "=== outbound network reachable? (should fail inside a --network none probe) ==="
python - <<'PY'
import socket
try:
    s = socket.create_connection(("1.1.1.1", 53), timeout=2)
    print("NETWORK REACHABLE (unexpected)")
    s.close()
except Exception as exc:
    print("network blocked:", type(exc).__name__)
PY
echo "=== ldconfig view: is libacl actually linked by a process we run? ==="
ldd /usr/bin/cp 2>/dev/null | grep libacl || echo "cp does not link libacl in this image build"
