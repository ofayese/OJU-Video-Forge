"""The narration image must keep the Kokoro neural TTS runtime.

PR #75 predated main's Kokoro install and its ``services/narration/Dockerfile``
dropped the TTS lock install and ``TTS_KOKORO_MODEL_DIR``. Nothing failed
loudly: ``app/speech_providers.py`` imports ``kokoro`` lazily behind a readiness
check, so the worker still started and simply degraded to
``tts_kokoro_runtime_missing`` at synthesis time. A silent downgrade of the
narrator is a functional regression, so it gets a build-file assertion.

These tests read the Dockerfiles, so they fail the moment a rebase or merge
reintroduces the pre-Kokoro narration image.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Every image that runs the narration worker, including the hardened candidate.
NARRATION_DOCKERFILES = (
    ROOT / "services" / "narration" / "Dockerfile",
    ROOT / "services" / "narration" / "Dockerfile.ffmpeg-hardened",
)


def _read(path: Path) -> str:
    assert path.is_file(), f"missing narration Dockerfile: {path}"
    return path.read_text(encoding="utf-8")


def test_narration_images_install_the_tts_lock():
    for dockerfile in NARRATION_DOCKERFILES:
        text = _read(dockerfile)
        assert "requirements-narration-tts.lock.txt" in text, (
            f"{dockerfile.name} no longer installs the Kokoro TTS lock; the "
            "worker would start and then fail synthesis with "
            "tts_kokoro_runtime_missing"
        )
        assert "pip install" in text


def test_narration_images_point_at_the_kokoro_model_dir():
    for dockerfile in NARRATION_DOCKERFILES:
        text = _read(dockerfile)
        assert "TTS_KOKORO_MODEL_DIR" in text, (
            f"{dockerfile.name} dropped TTS_KOKORO_MODEL_DIR; the provider "
            "catalog reports tts_kokoro_model_missing even when the volume is "
            "mounted"
        )


def test_hardened_image_bakes_the_spacy_pipeline():
    # misaki downloads en_core_web_sm at import time when it is absent, which
    # cannot work on the offline, read-only worker. The wheel must be pinned by
    # hash in the hardened image.
    text = _read(ROOT / "services" / "narration" / "Dockerfile.ffmpeg-hardened")
    assert "en_core_web_sm" in text
    assert "sha256=" in text


def test_narration_images_run_as_the_forge_user():
    for dockerfile in NARRATION_DOCKERFILES:
        text = _read(dockerfile)
        assert "USER 10001:10001" in text, f"{dockerfile.name} lost its non-root user"


def test_tts_dependencies_are_pinned_to_kokoro():
    # The lock is the source of truth for what the image installs; kokoro must
    # be in it, not silently commented out.
    lock = (ROOT / "requirements-narration-tts.lock.txt").read_text(encoding="utf-8")
    active = [line for line in lock.splitlines() if line and not line.startswith("#")]
    assert any(line.startswith("kokoro==") for line in active), (
        "kokoro is not an active requirement in the narration TTS lock"
    )
