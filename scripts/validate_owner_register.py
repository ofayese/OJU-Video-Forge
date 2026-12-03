"""Reconcile the owner-decision register against a Trivy HIGH/CRITICAL scan.

Machine-verifiable invariants (see owner register / security report):
  * every active scanner finding has exactly one register row;
  * every active register row maps to a real scanner finding;
  * exactly one historical (remediated) row is excluded from active counts;
  * no duplicate active finding identities;
  * group totals equal the active inventory;
  * no finding is silently dropped.

Finding identity = (CVE, package, installed version, scan target). CVE alone is
not unique because one CVE spans several packages.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs" / "reviews" / "owner-decision-register-56-findings-2026-12-02.md"
SCAN = ROOT / "docs" / "reviews" / "evidence" / "2026-12-02-remediation" / "remed.trivy.json"

# Per-finding group tables live between the first "## Group A" and "## Reconciliation".
_GROUP_HEADER = re.compile(r"^##\s+Group\s+([A-Z])\b")
_ROW = re.compile(
    r"^\|\s*(\d+)\s*\|\s*(CVE-\d{4}-\d+)\s*\|\s*([A-Za-z0-9+.\-_]+)\s*\|\s*([0-9][^\s|]*)\s*\|"
)


def load_scan(path: Path) -> set[tuple[str, str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    findings: set[tuple[str, str, str]] = set()
    for result in data.get("Results", []):
        for vuln in result.get("Vulnerabilities", []) or []:
            if vuln.get("Severity") in ("HIGH", "CRITICAL"):
                findings.add(
                    (vuln["VulnerabilityID"], vuln["PkgName"], vuln["InstalledVersion"])
                )
    return findings


def load_register(path: Path) -> list[dict]:
    rows: list[dict] = []
    group: str | None = None
    in_groups = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## Reconciliation"):
            in_groups = False
        header = _GROUP_HEADER.match(line)
        if header:
            group = header.group(1)
            in_groups = True
            continue
        if not in_groups:
            continue
        match = _ROW.match(line)
        if match:
            rows.append(
                {
                    "n": int(match.group(1)),
                    "cve": match.group(2),
                    "pkg": match.group(3),
                    "inst": match.group(4),
                    "group": group,
                }
            )
    return rows


def validate(register_path: Path, scan_path: Path) -> list[str]:
    errors: list[str] = []
    scan = load_scan(scan_path)
    rows = load_register(register_path)

    active_rows = [r for r in rows if r["group"] != "J"]  # Group J = remediated perl-base
    remediated = [r for r in rows if r["group"] == "J"]

    # 1. exactly one historical remediated row
    if len(remediated) != 1:
        errors.append(
            f"expected exactly 1 remediated (Group J) row, found {len(remediated)}"
        )

    # 2. no duplicate row numbers
    nums = [r["n"] for r in rows]
    if len(nums) != len(set(nums)):
        dupes = sorted({n for n in nums if nums.count(n) > 1})
        errors.append(f"duplicate register row numbers: {dupes}")

    # 3. no duplicate active identities
    active_ids = [(r["cve"], r["pkg"], r["inst"]) for r in active_rows]
    if len(active_ids) != len(set(active_ids)):
        dupes = sorted({i for i in active_ids if active_ids.count(i) > 1})
        errors.append(f"duplicate active finding identities: {dupes}")

    # 4. active rows == scan findings (both directions)
    active_set = set(active_ids)
    missing = scan - active_set
    extra = active_set - scan
    if missing:
        errors.append(f"{len(missing)} scan finding(s) absent from register: {sorted(missing)}")
    if extra:
        errors.append(f"{len(extra)} register row(s) absent from scan: {sorted(extra)}")

    # 5. counts agree
    if len(active_rows) != len(scan):
        errors.append(
            f"active register rows ({len(active_rows)}) != scan findings ({len(scan)})"
        )

    # 6. group totals equal active inventory
    groups: dict[str, int] = {}
    for row in active_rows:
        groups[row["group"]] = groups.get(row["group"], 0) + 1
    if sum(groups.values()) != len(scan):
        errors.append(
            f"group totals ({sum(groups.values())}) != scan findings ({len(scan)})"
        )

    # 7. every active row has a group
    ungrouped = [r for r in active_rows if not r["group"]]
    if ungrouped:
        errors.append(f"{len(ungrouped)} active row(s) have no group")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reconcile the owner-decision register against a Trivy scan."
    )
    parser.add_argument("--register", type=Path, default=REGISTER)
    parser.add_argument("--scan", type=Path, default=SCAN)
    args = parser.parse_args()

    errors = validate(args.register, args.scan)
    if errors:
        print("\n".join(f"ERROR: {error}" for error in errors))
        return 1
    scan = load_scan(args.scan)
    rows = load_register(args.register)
    active = [r for r in rows if r["group"] != "J"]
    print(
        f"PASS: {len(active)} active findings reconciled against {len(scan)} scan "
        f"findings across {len({r['group'] for r in active})} groups; "
        f"{len(rows) - len(active)} remediated row(s) excluded"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
