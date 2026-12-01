"""Read-only shape probe: confirms the acceptance script's assumptions about the
real listing payload and proves the approved row is present. Runs no writes.
Uses the deployed app's own describe_job against the live database, read-only.
"""

import json
import sys

sys.path.insert(0, "/opt/forge")

from sqlalchemy import select

from app.core import Job, SessionLocal
from app.deliverables import describe_job, artifacts_for_job, delivery_state

PROJECT = "fa2300f6-2704-4d9b-9c6d-4e6f390261a3"

with SessionLocal() as db:
    jobs = db.scalars(select(Job).where(Job.project_id == PROJECT)).all()
    print(json.dumps({"job_count": len(jobs)}))
    for job in jobs:
        arts = artifacts_for_job(db, job)
        state = delivery_state(db, job, arts)
        if state != "approved":
            print(json.dumps({"job": job.id, "state": state, "op": job.operation}))
            continue
        row = describe_job(db, job)
        print(json.dumps({
            "approved_job": job.id,
            "operation": row["operation"],
            "product_name": row["product_name"],
            "delivery_state": row["delivery_state"],
            "delivery_ready": row["delivery_ready"],
            "review": row["review"],
            "artifact_names": sorted(a["filename"] for a in row["artifacts"]),
            "artifact_media_types": {a["filename"]: a["media_type"] for a in row["artifacts"]},
            "video_sha256": next((a["sha256"] for a in row["artifacts"]
                                  if a["media_type"] == "video/mp4"), None),
            "provenance_present": row["provenance"] is not None,
            "keys": sorted(row.keys()),
        }, indent=2))
