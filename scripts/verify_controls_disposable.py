"""Verify the release-control configuration on a DISPOSABLE container.

Mirrors the candidate render-worker service exactly: user 10001, cap_drop ALL,
no cap_add, no-new-privileges, read-only rootfs, restricted tmpfs, internal-only
networks, memory/pids limits, Kokoro mount read-only. Production is untouched.
"""
from __future__ import annotations

import subprocess
import sys

IMAGE = sys.argv[1] if len(sys.argv) > 1 else "oju-narration-candidate:probe"
MODEL = r"C:\Users\akoso\oju-models\kokoro"

PROBE = r"""
echo "UID=$(id -u) GID=$(id -g)"
grep -E '^Cap(Eff|Prm|Bnd|Amb):' /proc/self/status
grep -E '^NoNewPrivs:' /proc/self/status
grep -E '^Seccomp:' /proc/self/status
echo "ROOTFS=$(awk '$2=="/"{print $4}' /proc/mounts)"
echo "TMP=$(awk '$2=="/tmp"{print $4}' /proc/mounts)"
echo "KOKORO=$(awk '$2=="/models/kokoro"{print $4}' /proc/mounts)"
echo "MEMLIMIT_BYTES=$(cat /sys/fs/cgroup/memory.max 2>/dev/null || cat /sys/fs/cgroup/memory/memory.limit_in_bytes 2>/dev/null || echo unknown)"
echo "PIDSMAX=$(cat /sys/fs/cgroup/pids.max 2>/dev/null || echo unknown)"
if touch /nope 2>/dev/null; then echo "ROOTFS_WRITABLE=yes"; else echo "ROOTFS_WRITABLE=no"; fi
if touch /models/kokoro/nope 2>/dev/null; then echo "MODEL_WRITABLE=yes"; else echo "MODEL_WRITABLE=no"; fi
"""


def main() -> int:
    args = [
        "docker", "run", "--rm",
        "--network", "none",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--memory", "2g",
        "--pids-limit", "128",
        "--user", "10001:10001",
        "-v", f"{MODEL}:/models/kokoro:ro",
        "--entrypoint", "sh",
        IMAGE, "-c", PROBE,
    ]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        print("PROBE FAILED:", r.stderr)
        return 1
    observed = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            # The uid probe emits "10001 GID=10001"; keep only the uid value.
            observed[k] = v.split()[0]
        elif ":" in line:
            k, v = line.split(":", 1)
            observed[k.strip()] = v.strip()

    required = {
        "UID": "10001",
        "CapEff": "0000000000000000",
        "CapPrm": "0000000000000000",
        "CapBnd": "0000000000000000",
        "NoNewPrivs": "1",
        "Seccomp": "2",
        "ROOTFS_WRITABLE": "no",
        "MODEL_WRITABLE": "no",
    }
    failures = 0
    print(f"{'control':18s} {'required':20s} {'observed':20s} ok")
    for key, want in required.items():
        got = observed.get(key, "<missing>")
        ok = got == want
        failures += 0 if ok else 1
        print(f"{key:18s} {want:20s} {got:20s} {'yes' if ok else 'NO'}")

    tmp = observed.get("TMP", "")
    for opt in ("noexec", "nosuid"):
        ok = opt in tmp.split(",")
        failures += 0 if ok else 1
        print(f"{'tmpfs:' + opt:18s} {'present':20s} {'present' if ok else 'absent':20s} "
              f"{'yes' if ok else 'NO'}")
    print(f"tmpfs full        : {tmp}")
    print(f"kokoro mount      : {observed.get('KOKORO')}")
    print(f"memory limit      : {observed.get('MEMLIMIT_BYTES')} bytes")
    print(f"pids limit        : {observed.get('PIDSMAX')}")
    print()
    print(f"FAILURES: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
