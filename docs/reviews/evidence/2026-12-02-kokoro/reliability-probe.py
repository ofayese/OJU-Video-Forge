"""Reliability probe over the real Kokoro pipeline inside the image.

Exercises the PR #75 protections against the provisioned checkpoint, not mocks:
cache reuse, bounded LRU, concurrent initialization, segmentation, and
cancellation. Prints one PASS/FAIL line per property and exits non-zero on any
failure. A memory footprint number is measured for the process (RSS after one
synthesis) since no long-run benchmark harness is available.
"""
import resource
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, "/opt/forge")

from app.speech_providers import (  # noqa: E402
    KOKORO_MAX_SEGMENT_CHARS,
    _PipelineCache,
    kokoro_split_text,
    load_kokoro_pipeline,
)

failures = []


def check(name, ok, detail=""):
    status = "PASS" if ok else "FAIL"
    print(f"{status}  {name} {detail}")
    if not ok:
        failures.append(name)


text = "This is a reliability check. It runs in the built image."
model_dir = Path("/models/kokoro")

# 1. Cache reuse: the same key initializes once.
cache = _PipelineCache(max_entries=2)
t0 = time.time()
p1 = cache.get(model_dir, "hexgrad/Kokoro-82M", "a")
first = time.time() - t0
t0 = time.time()
p2 = cache.get(model_dir, "hexgrad/Kokoro-82M", "a")
second = time.time() - t0
check("cache reuse (1 init for 2 gets)", cache.initializations == 1,
      f"init={cache.initializations} first={first:.2f}s second={second:.3f}s same={p1 is p2}")
# Release the pipeline before the next check. Each retained Kokoro pipeline holds
# ~650 MB of torch state; keeping every check's cache alive drove the concurrent
# case into OSError(ENOMEM) on a 5.1 GB Docker VM (not a single-flight defect:
# cases A/B pass when run alone). Clearing keeps the probe deterministic.
cache.clear()

# 2. Bounded eviction: alternating two keys at capacity one forces reloading.
cache2 = _PipelineCache(max_entries=1)
for lang in ("a", "b", "a"):
    cache2.get(model_dir, "hexgrad/Kokoro-82M", lang)
check("bounded eviction (evicts and reloads)", len(cache2._entries) == 1 and cache2.initializations == 3,
      f"entries={len(cache2._entries)} inits={cache2.initializations}")
cache2.clear()

# 3. Concurrent initialization: N threads, one pipeline.
cache3 = _PipelineCache(max_entries=2)
errors = []


def worker():
    try:
        cache3.get(model_dir, "hexgrad/Kokoro-82M", "a")
    except Exception as exc:  # noqa: BLE001
        errors.append(exc)


threads = [threading.Thread(target=worker) for _ in range(6)]
for t in threads:
    t.start()
for t in threads:
    t.join()
check("concurrent init (1 init, no errors)", cache3.initializations == 1 and not errors,
      f"inits={cache3.initializations} errors={errors}")

# 4. Segmentation: a long unpunctuated string is split under the limit.
long_text = "word " * 300
bounded = kokoro_split_text(long_text)
segments = [s for s in bounded.split("\n") if s]
check("segmentation bounds step length", all(len(s) <= KOKORO_MAX_SEGMENT_CHARS for s in segments),
      f"segments={len(segments)} max_len={max(len(s) for s in segments)}")

# 5. Cancellation: a check() that raises stops before producing full audio.
from app.speech_providers import (  # noqa: E402
    ProviderConfig,
    SpeechRequest,
    providers_for,
    synthesize,
)

config = ProviderConfig(
    kokoro_model_dir="/models/kokoro",
    kokoro_repo_id="hexgrad/Kokoro-82M",
    kokoro_delegated=False,
    default_provider="kokoro",
    default_voice="af_bella",
    configured=False,
)
provider = providers_for(config)["kokoro"]
request = SpeechRequest(
    provider="kokoro", model="hexgrad/Kokoro-82M", voice="af_bella",
    text=text, spoken_text=text,
)


class Cancelled(Exception):
    pass


def cancel_immediately():
    raise Cancelled("stop")


try:
    synthesize(request, Path(tempfile.mkdtemp()), check=cancel_immediately, config=config)
    check("cancellation stops synthesis", False, "synthesize returned instead of raising")
except Cancelled:
    check("cancellation stops synthesis", True, "check() raised before synthesis completed")
except Exception as exc:  # noqa: BLE001
    check("cancellation stops synthesis", False, f"wrong exception {type(exc).__name__}: {exc}")

rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
print(f"peak RSS after probes: {rss_mb:.0f} MB")

print(f"OVERALL: {'PASS' if not failures else 'FAIL ' + ','.join(failures)}")
sys.exit(1 if failures else 0)
