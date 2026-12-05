"""Production-realistic concurrency: N threads at the image's default 8 MB stack.

The reliability probe uses 6 simultaneous torch initializations as a stress test;
that needs ~6 x (8 MB stack) + torch's allocator and exhausts a 5.1 GB VM
(OSError ENOMEM) while still reporting inits=1 - i.e. single-flight held. This
measures the production shape (UVICORN_WORKERS=1, one narration job at a time).
"""
import resource
import sys
import threading
from pathlib import Path

sys.path.insert(0, "/opt/forge")

from app.speech_providers import _PipelineCache  # noqa: E402

MODEL = Path("/models/kokoro")
for n in (1, 2, 3):
    cache = _PipelineCache(max_entries=2)
    errors, out = [], []

    def worker():
        try:
            out.append(cache.get(MODEL, "hexgrad/Kokoro-82M", "a"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}: {exc}")

    ts = [threading.Thread(target=worker) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    same = len({id(o) for o in out}) <= 1
    print(f"threads={n} inits={cache.initializations} ok={len(out)} "
          f"same_object={same} errors={errors} peak={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.0f}MB")
    cache.clear()
