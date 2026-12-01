import os, sys, json
sys.path.insert(0, "/app")
os.environ.setdefault("APP_ENV", "development")
from app.core import SessionLocal, NarrationRevision

db = SessionLocal()
try:
    r = db.query(NarrationRevision).filter(
        NarrationRevision.narration_id == "df694561-ffc6-4008-8d21-0197121b7c38",
        NarrationRevision.revision == 2).one()
    for s in r.script:
        print(json.dumps(s, indent=2)[:4000])
finally:
    db.close()
