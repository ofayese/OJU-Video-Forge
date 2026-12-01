import os, sys, json, hashlib
sys.path.insert(0, "/app")
os.environ.setdefault("APP_ENV", "development")
from app.core import SessionLocal, NarrationRevision

EXPECTED = "fdba3cc4ee5c7ed353541d229ef068d8f47765a07be7cdcf19b3ba91904fd34e"
db = SessionLocal()
try:
    r = db.query(NarrationRevision).filter(
        NarrationRevision.narration_id == "df694561-ffc6-4008-8d21-0197121b7c38",
        NarrationRevision.revision == 2).one()
    variants = {
        "json.dumps(script, sort_keys=True)": json.dumps(r.script, sort_keys=True),
        "compact sort_keys": json.dumps(r.script, sort_keys=True, separators=(",", ":")),
        "ensure_ascii=False": json.dumps(r.script, sort_keys=True, ensure_ascii=False),
    }
    for label, text in variants.items():
        print(label, hashlib.sha256(text.encode()).hexdigest())
    print("expected", EXPECTED)
finally:
    db.close()
