import os, sys, json, subprocess
sys.path.insert(0, "/app")
os.environ.setdefault("APP_ENV", "development")
from app.core import SessionLocal, Narration, NarrationRevision, Job, MediaAsset

db = SessionLocal()
try:
    n = db.get(Narration, "df694561-ffc6-4008-8d21-0197121b7c38")
    print("NARRATION:", n.id, n.project_id, n.stage, "rev", n.revision, "approved_rev", n.approved_revision)
    print("NARRATION.options:", json.dumps(n.options, indent=2, sort_keys=True))
    for r in db.query(NarrationRevision).filter(NarrationRevision.narration_id == n.id).order_by(NarrationRevision.revision):
        script = r.script
        segs = script.get("segments") if isinstance(script, dict) else None
        print(f"--- revision {r.revision}: editor={r.editor_id} approved_by={r.approved_by} at={r.approved_at}")
        if segs:
            for s in segs:
                print("   SEG", s.get("id"), "start", s.get("start"), "end", s.get("end"), "|", (s.get("text") or "")[:90])
        else:
            print("   script keys:", list(script) if isinstance(script, dict) else type(script))
    j = db.get(Job, "d61b1186-ce12-4d93-8bd2-39056f021705")
    print("JOB.spec:", json.dumps(j.spec, indent=2, sort_keys=True))
    print("JOB.artifact_id:", j.artifact_id, "status:", j.status, "review_version:", j.review_version)
finally:
    db.close()
