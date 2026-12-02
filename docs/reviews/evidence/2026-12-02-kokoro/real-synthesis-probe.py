"""Real Kokoro synthesis against the provisioned checkpoint, inside the image.

Uses the same public entry point the worker uses (``speech_providers.synthesize``)
with an explicit ProviderConfig, so this is not a mocked import. Writes audio to
a temp directory (the worker runs with a read-only root filesystem).
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, "/opt/forge")

from app.speech_providers import (  # noqa: E402
    KOKORO_PIPELINES,
    ProviderConfig,
    SpeechRequest,
    providers_for,
    synthesize,
)

config = ProviderConfig(
    kokoro_model_dir="/models/kokoro",
    kokoro_repo_id="hexgrad/Kokoro-82M",
    kokoro_native_wpm=165.0,
    kokoro_delegated=False,
    default_provider="kokoro",
    default_voice="af_bella",
    configured=False,
)
provider = providers_for(config)["kokoro"]
print("provider status:", provider.status())

text = "Security remediation verification. This is a real Kokoro synthesis run."
request = SpeechRequest(
    provider="kokoro",
    model="hexgrad/Kokoro-82M",
    model_revision=provider.definition.model_revision,
    voice="af_bella",
    text=text,
    spoken_text=text,
)

out_dir = Path(tempfile.mkdtemp())
t0 = time.time()
result = synthesize(request, out_dir, check=lambda: None, config=config)
elapsed = time.time() - t0
size = result.path.stat().st_size
print(f"SYNTHESIS OK {elapsed:.2f}s bytes={size} duration={result.duration_seconds:.3f}s "
      f"rate={result.sample_rate} fmt={result.audio_format}")
print(f"pipeline initializations={KOKORO_PIPELINES.initializations}")

# Reuse: a second synthesis with the same voice must not re-initialize.
t1 = time.time()
request2 = request.model_copy(update={"text": "Second run reuses the pipeline.",
                                      "spoken_text": "Second run reuses the pipeline."})
result2 = synthesize(request2, out_dir, check=lambda: None, config=config)
print(f"SECOND SYNTHESIS {time.time() - t1:.2f}s initializations={KOKORO_PIPELINES.initializations} "
      f"bytes={result2.path.stat().st_size}")
assert KOKORO_PIPELINES.initializations == 1, (
    "pipeline was rebuilt on the second synthesis; the PR #75 cache reuse broke"
)
print("CACHE REUSE OK")
