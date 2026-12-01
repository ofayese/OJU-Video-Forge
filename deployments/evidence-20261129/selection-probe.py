"""Simulates the acceptance script's target-selection logic against the real,
read-only listing payload, without authenticating. Confirms the script would pick
the narrated video and would find every artifact it expects.
"""

import json
import sys

sys.path.insert(0, "/opt/forge")

from sqlalchemy import select

from app.core import Job, SessionLocal
from app.deliverables import artifacts_for_job, delivery_state, describe_job

PROJECT = "fa2300f6-2704-4d9b-9c6d-4e6f390261a3"
EXPECTED = "7527f2c64fda1cd368845198047db3d399be3e3586539d13cb7da82bedc27d90"
CONTAMINATED = ("c597c93a-6e01-46b3-b30f-15351b482bd5", "3c6cbe2a-7a8e-466f-aec4-5c44b10d101f")

with SessionLocal() as db:
    jobs = db.scalars(select(Job).where(Job.project_id == PROJECT)).all()
    rows = []
    for job in jobs:
        arts = artifacts_for_job(db, job)
        if delivery_state(db, job, arts) == "approved":
            rows.append(describe_job(db, job))


def video_of(r):
    return next((a for a in r.get("artifacts") or [] if a.get("media_type") == "video/mp4"), None)


target = next((r for r in rows if (video_of(r) or {}).get("sha256") == EXPECTED), None)
blob = json.dumps(rows)
print(json.dumps({
    "approved_rows": len(rows),
    "would_select_by_sha256": bool(target),
    "selected_job": target["job_id"] if target else None,
    "selected_product": target["product_name"] if target else None,
    "artifacts": sorted(a["filename"] for a in target["artifacts"]) if target else [],
    "audio_present": any(a["media_type"] == "audio/wav" for a in target["artifacts"]) if target else False,
    "subs_present": sorted(a["filename"] for a in target["artifacts"]
                           if a["filename"].endswith((".srt", ".vtt"))) if target else [],
    "video_downloadable": (video_of(target) or {}).get("downloadable") if target else None,
    "contaminated_absent_from_rows": all(x not in blob for x in CONTAMINATED),
}, indent=2))
