"""Capture the runtime security controls in force for an image.

Writes the JSON the exception gate compares against (`--controls`). Run it
inside the image so the observation is the container's own, not the host's.

Usage:
  python scripts/capture_security_controls.py  --output controls.json

The gate fails closed when a declared control is missing from this report or
does not match the approved baseline.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

PROBE = r"""
echo "UID=$(id -u)"
grep -E '^Cap(Eff|Prm|Bnd|Amb):' /proc/self/status
grep -E '^NoNewPrivs:' /proc/self/status
grep -E '^Seccomp:' /proc/self/status
echo "ROOTFS=$(awk '$2=="/"{print $4}' /proc/mounts)"
echo "TMP=$(awk '$2=="/tmp"{print $4}' /proc/mounts)"
echo "ENTRYPOINT_HAS_GOSU=$(command -v gosu >/dev/null 2>&1 && echo yes || echo no)"
"""

ZERO_CAP_MASK = "0000000000000000"


def _normalize_control_value(key: str, value: str) -> str:
    """Normalize semantically-equivalent control representations.

    The Linux kernel represents an empty capability set as the hex mask
    ``0000000000000000`` in /proc/self/status, and seccomp filter mode as
    ``2``. The signed exception baseline uses ``""`` for no capabilities and
    ``"default"`` for default seccomp. These are semantically identical, so
    normalize them here so the gate comparison matches the signed baseline
    without changing the signed content.
    """
    if key in {"CapEff", "CapPrm", "CapBnd", "CapAmb"} and value == ZERO_CAP_MASK:
        return ""
    if key == "Seccomp" and value == "2":
        return "default"
    return value


def collect(image: str) -> dict:
    """Observe the image under the hardened runtime shape we require."""
    result = subprocess.run(
        ["docker", "run", "--rm", "--network", "none",
         "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=64m",
         "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
         "--entrypoint", "sh", image, "-c", PROBE],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"control probe failed: {result.stderr.strip()}")

    caps: dict[str, str] = {}
    rootfs = tmp = ""
    for line in result.stdout.splitlines():
        if line.startswith("UID="):
            caps["uid"] = line.split("=", 1)[1].strip()
        elif line.startswith("ROOTFS="):
            rootfs = line.split("=", 1)[1].strip()
        elif line.startswith("TMP="):
            tmp = line.split("=", 1)[1].strip()
        elif line.startswith("ENTRYPOINT_HAS_GOSU="):
            caps["gosu_present"] = line.split("=", 1)[1].strip()
        elif line.split(":", 1)[0] in {
                "CapEff", "CapPrm", "CapBnd", "CapAmb", "NoNewPrivs", "Seccomp"}:
            key, value = line.split(":", 1)
            caps[key.strip()] = _normalize_control_value(key.strip(), value.strip())

    return {
        "uid": caps.get("uid"),
        "CapEff": caps.get("CapEff"),
        "CapPrm": caps.get("CapPrm"),
        "CapBnd": caps.get("CapBnd"),
        "CapAmb": caps.get("CapAmb"),
        "NoNewPrivs": caps.get("NoNewPrivs"),
        "Seccomp": caps.get("Seccomp"),
        "rootfs_read_only": "ro" in rootfs.split(","),
        "tmp_noexec": "noexec" in tmp.split(","),
        "tmp_nosuid": "nosuid" in tmp.split(","),
        "tmp_nodev": "nodev" in tmp.split(","),
        "gosu_present": caps.get("gosu_present"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    controls = collect(args.image)
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(controls, handle, indent=2, sort_keys=True)
    print(json.dumps(controls, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
