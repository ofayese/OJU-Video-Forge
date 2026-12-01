import os, sys, json
sys.path.insert(0, "/app")
os.environ.setdefault("APP_ENV", "development")
from app.core import SessionLocal, NarrationRevision

db = SessionLocal()
try:
    for r in db.query(NarrationRevision).filter(
            NarrationRevision.narration_id == "df694561-ffc6-4008-8d21-0197121b7c38"
    ).order_by(NarrationRevision.revision):
        print(f"=== revision {r.revision} (approved_by={r.approved_by}) ===")
        script = r.script
        items = script if isinstance(script, list) else script.get("segments", [])
        print("  segment count:", len(items))
        total_end = 0.0
        for s in items:
            if not isinstance(s, dict):
                print("   RAW:", repr(s)[:120]); continue
            st, en = s.get("start"), s.get("end")
            try:
                total_end = max(total_end, float(en or 0))
            except (TypeError, ValueError):
                pass
            text = (s.get("text") or s.get("narration") or s.get("script") or "")
            print(f"   [{st} -> {en}] {str(text)[:110]}")
        print("  max end:", total_end)
        print("  keys:", sorted({k for s in items if isinstance(s, dict) for k in s}))
finally:
    db.close()
