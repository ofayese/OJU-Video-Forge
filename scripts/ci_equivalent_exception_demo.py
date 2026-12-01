"""CI-equivalent demonstration of the exception policy.

Proves the property the owner asked for explicitly: an exception covering ONLY
CVE-2026-37555 must leave CI BLOCKED by the remaining 60 HIGH findings.

Reproduces the workflow's decision steps against the real scan, the real layer
set and the real runtime controls of the candidate image. Writes a transcript
that can be attached to the decision package.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
GATE = HERE / "validate_v3.py"
SCAN = HERE / "scan-candidate.json"
LAYERS = HERE / "narration-layers.json"
CONTROLS = HERE / "cand-controls.json"

IMAGE = "sha256:8e08226350e9dd0e4a8799d13ae09475d050f6d4b6cc1b4854672dcdca92a39a"
REVISION = "584672ba0acee4a90ceb74681bc44d3dbe1e4d68"
NOW = "2026-12-01T12:00:00+00:00"

SCAN_DATA = json.loads(SCAN.read_text(encoding="utf-8"))
LAYER_DATA = json.loads(LAYERS.read_text(encoding="utf-8"))
CONTROL_DATA = json.loads(CONTROLS.read_text(encoding="utf-8"))

# Every blocking finding, as (cve, package, installed).
def blocking_rows():
    out = []
    for r in SCAN_DATA.get("Results", []):
        for v in r.get("Vulnerabilities") or []:
            if v.get("Severity") in ("HIGH", "CRITICAL"):
                out.append((v["VulnerabilityID"], v["PkgName"],
                            v["InstalledVersion"]))
    return out


ROWS = blocking_rows()
ONLY_CVE = "CVE-2026-37555"


def manifest(findings, *, approve=True, **over):
    body = {
        "status": "approved" if approve else "proposed",
        "owner_approval_ref": "SECEX-2026-002" if approve else None,
        "image": IMAGE,
        "oci_revision": REVISION,
        "expires": "2026-12-31T23:59:59Z",
        "revoked": False,
        "layer_digests": LAYER_DATA,
        "controls": {
            "uid": "10001",
            "CapEff": "0000000000000000",
            "CapBnd": "0000000000000000",
            "NoNewPrivs": "1",
            "rootfs_read_only": True,
            "tmp_noexec": True,
        },
        "findings": [
            {"cve": c, "component": p, "installed": v} for c, p, v in findings
        ],
    }
    body.update(over)
    return {"active": body}


def run(tmp: Path, tag: str, man: dict):
    m = tmp / f"{tag}.yaml"
    m.write_text(yaml.safe_dump(man, sort_keys=False), encoding="utf-8")
    r = subprocess.run(
        [sys.executable, str(GATE),
         "--trivy", str(SCAN), "--exceptions", str(m),
         "--oci-revision", REVISION, "--layers", str(LAYERS),
         "--controls", str(CONTROLS), "--now", NOW, "--image", IMAGE],
        capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr)


def main() -> int:
    only = [row for row in ROWS if row[0] == ONLY_CVE]
    rest = [row for row in ROWS if row[0] != ONLY_CVE]
    print(f"blocking findings total      : {len(ROWS)}")
    print(f"covering only {ONLY_CVE:<14}: {len(only)}")
    print(f"left uncovered               : {len(rest)}")
    print()

    failures = 0
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        cases = [
            ("A. no exception at all (default policy)",
             {"proposed": manifest(ROWS, approve=False)["active"]}, 1),
            ("B. exception for ONLY CVE-2026-37555, approved",
             manifest(only), 1),
            ("C. exception for all 61, approved (FULL coverage)",
             manifest(ROWS), 0),
            ("D. CVE-2026-37555 exception, expired",
             manifest(only, expires="2026-11-30T23:59:59Z"), 1),
            ("E. CVE-2026-37555 exception, revoked",
             manifest(only, revoked=True), 1),
            ("F. CVE-2026-37555 exception, no approval ref",
             manifest(only, owner_approval_ref=None), 1),
        ]

        for label, man, expected in cases:
            code, out = run(tmp, label.split(".")[0], man)
            ok = (code == expected)
            if not ok:
                failures += 1
            print(f"[{'PASS' if ok else '**WRONG**'}] {label}")
            print(f"        exit={code} expected={expected}")
            for line in out.splitlines()[:3]:
                print(f"        | {line[:130]}")
            # For case B, prove the failure names the 60 uncovered findings.
            if label.startswith("B."):
                uncovered = [ln for ln in out.splitlines() if "UNCOVERED" in ln]
                print(f"        -> gate reported {len(uncovered)} UNCOVERED "
                      f"findings (expected {len(rest)})")
                if len(uncovered) != len(rest):
                    failures += 1
                    print("        **WRONG**: uncovered count mismatch")
                sample = uncovered[:3]
                for ln in sample:
                    print(f"           {ln.strip()[:110]}")
            print()

    print(f"failures: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
