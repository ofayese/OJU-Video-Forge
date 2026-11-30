"""Read-only: run the real deliverables listing logic against the live DB.

No writes. Reproduces exactly what GET /v1/projects/{id}/deliverables would build
for each project, so eligibility can be observed without authenticating as anyone.
"""
import os, sys
sys.path.insert(0, "/app")
os.environ.setdefault("APP_ENV", "development")
from app.core import SessionLocal
from app import deliverables as delivery
from app.core import ARTIFACT_ROOT

PROJECTS = {
    "A 2f7db182 testproject-1 (ojutest)": "2f7db182-5237-40d9-b001-4009e97263e6",
    "B 028afed6 counsel-desk (ojutest)": "028afed6-2fbf-450d-a85d-8efb2f0d710c",
    "C fa2300f6 counsel-desk (akoso)": "fa2300f6-2704-4d9b-9c6d-4e6f390261a3",
}

db = SessionLocal()
try:
    for label, pid in PROJECTS.items():
        jobs = delivery.list_jobs(db, pid)
        print(f"\n=== {label} ===")
        print(f"    list_jobs -> {len(jobs)} delivery-eligible operation(s)")
        for job in jobs:
            if delivery.is_quarantined(db, job):
                print(f"    job={job.id} QUARANTINED (excluded)")
                continue
            arts = delivery.artifacts_for_job(db, job)
            state = delivery.delivery_state(db, job, arts)
            print(f"    job={job.id} op={job.operation} status={job.status} "
                  f"artifacts={len(arts)} state={state} "
                  f"ready={delivery.delivery_ready(db, job, arts)}")
            for a in arts:
                print(f"        artifact={a.id} {a.filename} {a.media_type} {a.size_bytes}B")
finally:
    db.close()
