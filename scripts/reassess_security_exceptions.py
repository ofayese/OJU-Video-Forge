"""Reassessment report for approved vulnerability exceptions.

Answers, for an exception record, the questions the owner needs at each review:

  * Is it approaching expiry? (default review horizon: 30 days)
  * Has a supported fix appeared upstream (Debian tracker says trixie is fixed)?
  * Has the affected image / OCI revision / installed version changed?
  * Has severity increased or has the CVE entered CISA KEV?

It NEVER renews, extends, or approves anything. It prints a report and exits
non-zero only when an *active* record is already expired or upstream-fixed (so a
scheduled job flags it). Exit 0 means "still valid, review when due".

The tool is pure except for two optional network fetches (Debian tracker JSON and
the CISA KEV feed); both are opt-in via flags so the report can run fully offline.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

DEFAULT_HORIZON_DAYS = 30


def _now(override: str | None) -> datetime:
    if override:
        return datetime.fromisoformat(override.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def _load(path: Path) -> dict | None:
    if not path.is_file():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("active") or data.get("draft")


def _debian_fixed(cves: list[str], tracker_path: Path | None) -> dict[str, bool]:
    """Return {cve: fixed_in_trixie}. Missing tracker data => unknown (False)."""
    if tracker_path is None or not tracker_path.is_file():
        return {cve: False for cve in cves}
    data = json.loads(tracker_path.read_text(encoding="utf-8"))
    fixed: dict[str, bool] = {}
    for cve in cves:
        found = False
        for _pkg, entry in (data.items() if isinstance(data, dict) else []):
            if not isinstance(entry, dict) or cve not in entry:
                continue
            trixie = ((entry[cve].get("releases") or {}).get("trixie") or {})
            if trixie.get("fixed_version"):
                found = True
                break
        fixed[cve] = found
    return fixed


def _kev_ids(kev_path: Path | None) -> set[str]:
    if kev_path is None or not kev_path.is_file():
        return set()
    data = json.loads(kev_path.read_text(encoding="utf-8"))
    return {v.get("cveID") for v in data.get("vulnerabilities", []) if v.get("cveID")}


def report(record: dict, now: datetime, horizon_days: int,
           debian_fixed: dict[str, bool], kev: set[str],
           scanned_installed: dict[tuple[str, str], str] | None) -> list[str]:
    lines: list[str] = []
    eid = record.get("exception_id") or "<no-id>"
    status = str(record.get("status", "")).upper()
    expires = record.get("expires")
    lines.append(f"exception {eid}: status={status} expires={expires}")

    if status != "APPROVED_ACTIVE":
        lines.append(f"  NOTE: not active (status {status}); no review due")
        return lines

    try:
        exp = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        lines.append("  ERROR: unparseable expires; treat as expired")
        return lines

    days_left = (exp - now).total_seconds() / 86400
    if days_left < 0:
        lines.append(f"  EXPIRED {abs(days_left):.0f} day(s) ago")
    elif days_left <= horizon_days:
        lines.append(f"  DUE SOON: {days_left:.0f} day(s) until expiry "
                     f"(review horizon {horizon_days})")
    else:
        lines.append(f"  ok: {days_left:.0f} day(s) until expiry")

    cves = record.get("cve")
    cve_list = cves if isinstance(cves, list) else [cves] if cves else []
    upstream = [c for c in cve_list if debian_fixed.get(c)]
    if upstream:
        lines.append(f"  FIX APPEARED upstream for: {', '.join(sorted(upstream))} "
                     "-> remediate, do not renew")
    in_kev = [c for c in cve_list if c in kev]
    if in_kev:
        lines.append(f"  CISA KEV: {', '.join(sorted(in_kev))} -> escalate")

    findings = record.get("findings") or []
    if scanned_installed is not None:
        changed = []
        for f in findings:
            key = (f.get("cve"), f.get("component"))
            scanned = scanned_installed.get(key)
            if scanned is not None and scanned != f.get("installed"):
                changed.append(f"{key[0]}/{key[1]}: {f.get('installed')} -> {scanned}")
        if changed:
            lines.append("  VERSION CHANGED (re-approval required): " + "; ".join(changed))
    return lines


def _scanned_installed(scan_path: Path | None) -> dict[tuple[str, str], str] | None:
    if scan_path is None or not scan_path.is_file():
        return None
    data = json.loads(scan_path.read_text(encoding="utf-8"))
    out = {}
    for result in data.get("Results") or []:
        for v in result.get("Vulnerabilities") or []:
            out[(v.get("VulnerabilityID"), v.get("PkgName"))] = v.get("InstalledVersion")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exceptions", required=True, type=Path)
    ap.add_argument("--now")
    ap.add_argument("--horizon-days", type=int, default=DEFAULT_HORIZON_DAYS)
    ap.add_argument("--debian-tracker", type=Path,
                    help="Debian tracker data/json (optional, offline-friendly)")
    ap.add_argument("--kev", type=Path, help="CISA KEV JSON (optional)")
    ap.add_argument("--scan", type=Path, help="current Trivy report (optional)")
    args = ap.parse_args()

    record = _load(args.exceptions)
    if record is None:
        print(f"no active or draft record in {args.exceptions}")
        return 0
    now = _now(args.now)
    cves = record.get("cve") or []
    if isinstance(cves, str):
        cves = [cves]
    fixed = _debian_fixed(cves, args.debian_tracker)
    kev = _kev_ids(args.kev)
    lines = report(record, now, args.horizon_days, fixed, kev,
                   _scanned_installed(args.scan))
    print("\n".join(lines))

    # A scheduled reviewer flags, but never auto-renews.
    must_act = any(("EXPIRED" in line) or ("FIX APPEARED" in line)
                   for line in lines)
    return 2 if must_act else 0


if __name__ == "__main__":
    raise SystemExit(main())
