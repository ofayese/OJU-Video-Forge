"""Kokoro pipeline reuse and bounded segmentation.

These pin the two reliability defects:

1. Every narration segment used to rebuild KModel + KPipeline. A three-segment
   job performed three initializations and peak RSS grew by roughly 250 MB per
   segment; a six-segment job exhausted a 4.5 GB container.
2. Cancellation was only checked between newline-delimited chunks, so one long
   paragraph became a single step that could not be interrupted.

The cache tests here are deliberately independent of the neural runtime: they
substitute the loader, so they run in CI without torch or a provisioned model.
The integration measurements live in ``tests/test_kokoro_pipeline_live.py`` and
skip when the runtime is absent.
"""
from __future__ import annotations

import threading

import pytest

from app import speech_providers as sp


@pytest.fixture(autouse=True)
def _clear_cache():
    sp.KOKORO_PIPELINES.clear()
    yield
    sp.KOKORO_PIPELINES.clear()


class _FakePipeline:
    def __init__(self, tag):
        self.tag = tag


def test_identical_settings_initialize_once(monkeypatch):
    calls = []

    def fake_load(model_dir, repo_id, language_code):
        calls.append((str(model_dir), repo_id, language_code))
        return (object(), _FakePipeline(len(calls)))

    monkeypatch.setattr(sp, "load_kokoro_pipeline", fake_load)
    first = sp.KOKORO_PIPELINES.get(sp.Path("/models/kokoro"), "hexgrad/Kokoro-82M", "a")
    second = sp.KOKORO_PIPELINES.get(sp.Path("/models/kokoro"), "hexgrad/Kokoro-82M", "a")
    third = sp.KOKORO_PIPELINES.get(sp.Path("/models/kokoro"), "hexgrad/Kokoro-82M", "a")

    assert len(calls) == 1
    assert first is second is third
    assert sp.KOKORO_PIPELINES.initializations == 1


def test_voice_change_does_not_reload(monkeypatch):
    """af_bella, af_heart and am_michael share the American G2P graph."""
    calls = []
    monkeypatch.setattr(
        sp, "load_kokoro_pipeline",
        lambda m, r, l: (calls.append(l), (object(), _FakePipeline(l)))[1])

    for voice in ("af_bella", "af_heart", "am_michael"):
        lang = "b" if sp.kokoro_accent(voice) == "en-GB" else "a"
        sp.KOKORO_PIPELINES.get(sp.Path("/models/kokoro"), "hexgrad/Kokoro-82M", lang)
    assert calls == ["a"]
    assert sp.KOKORO_PIPELINES.initializations == 1


def test_british_voice_uses_separate_entry(monkeypatch):
    """bf_emma needs the British G2P graph, so it is a different cache key."""
    calls = []
    monkeypatch.setattr(
        sp, "load_kokoro_pipeline",
        lambda m, r, l: (calls.append(l), (object(), _FakePipeline(l)))[1])

    sp.KOKORO_PIPELINES.get(sp.Path("/models/kokoro"), "hexgrad/Kokoro-82M", "a")
    sp.KOKORO_PIPELINES.get(sp.Path("/models/kokoro"), "hexgrad/Kokoro-82M", "b")
    assert calls == ["a", "b"]


@pytest.mark.parametrize("changed", [
    ("/models/other", "hexgrad/Kokoro-82M", "a"),
    ("/models/kokoro", "hexgrad/Kokoro-82M-v2", "a"),
    ("/models/kokoro", "hexgrad/Kokoro-82M", "b"),
])
def test_incompatible_configuration_reinitializes(monkeypatch, changed):
    calls = []
    monkeypatch.setattr(
        sp, "load_kokoro_pipeline",
        lambda m, r, l: (calls.append((str(m), r, l)), (object(), _FakePipeline(l)))[1])

    sp.KOKORO_PIPELINES.get(sp.Path("/models/kokoro"), "hexgrad/Kokoro-82M", "a")
    sp.KOKORO_PIPELINES.get(sp.Path(changed[0]), changed[1], changed[2])
    assert len(calls) == 2


def test_failed_load_does_not_poison_cache(monkeypatch):
    attempts = {"n": 0}

    def flaky(model_dir, repo_id, language_code):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("load blew up")
        return (object(), _FakePipeline("ok"))

    monkeypatch.setattr(sp, "load_kokoro_pipeline", flaky)

    with pytest.raises(RuntimeError):
        sp.KOKORO_PIPELINES.get(sp.Path("/m"), "repo", "a")
    assert len(sp.KOKORO_PIPELINES) == 0  # nothing cached

    pipeline = sp.KOKORO_PIPELINES.get(sp.Path("/m"), "repo", "a")
    assert pipeline.tag == "ok"
    assert attempts["n"] == 2


def test_concurrent_callers_initialize_once(monkeypatch):
    """Single-flight: concurrent segments must not each build a model."""
    calls = []
    barrier = threading.Barrier(4)

    def slow_load(model_dir, repo_id, language_code):
        calls.append(1)
        threading.Event().wait(0.05)
        return (object(), _FakePipeline("shared"))

    monkeypatch.setattr(sp, "load_kokoro_pipeline", slow_load)
    results = []

    def worker():
        barrier.wait()
        results.append(sp.KOKORO_PIPELINES.get(sp.Path("/m"), "repo", "a"))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(calls) == 1
    assert len(results) == 4
    assert all(r is results[0] for r in results)


def test_cache_is_bounded_lru(monkeypatch):
    monkeypatch.setattr(
        sp, "load_kokoro_pipeline",
        lambda m, r, l: (object(), _FakePipeline(f"{m}{r}{l}")))
    small = sp._PipelineCache(max_entries=2)
    small.get(sp.Path("/m1"), "r", "a")
    small.get(sp.Path("/m2"), "r", "a")
    assert len(small) == 2
    small.get(sp.Path("/m3"), "r", "a")
    assert len(small) == 2  # evicted the LRU
    assert small.initializations == 3


def test_clear_releases_entries(monkeypatch):
    monkeypatch.setattr(
        sp, "load_kokoro_pipeline", lambda m, r, l: (object(), _FakePipeline(l)))
    sp.KOKORO_PIPELINES.get(sp.Path("/m"), "repo", "a")
    assert len(sp.KOKORO_PIPELINES) == 1
    sp.KOKORO_PIPELINES.clear()
    assert len(sp.KOKORO_PIPELINES) == 0


def test_clear_waits_for_inflight_load(monkeypatch):
    started = threading.Event()
    release = threading.Event()
    clearing = threading.Event()
    cleared = threading.Event()
    cache = sp._PipelineCache()

    def load(*args):
        started.set()
        assert release.wait(5)
        return object(), _FakePipeline("loaded")

    def clear():
        clearing.set()
        cache.clear()
        cleared.set()

    monkeypatch.setattr(sp, "load_kokoro_pipeline", load)
    loader = threading.Thread(target=cache.get, args=(sp.Path("/m"), "repo", "a"))
    loader.start()
    clearer = threading.Thread(target=clear)
    try:
        assert started.wait(5)
        clearer.start()
        assert clearing.wait(5)
        assert not cleared.wait(0.1)
    finally:
        release.set()
        loader.join(5)
        if clearer.ident is not None:
            clearer.join(5)
    assert not loader.is_alive()
    assert not clearer.is_alive()
    assert cleared.is_set()
    assert len(cache) == 0


# ---------------------------------------------------------------------------
# Bounded segmentation: the cancellation granularity
# ---------------------------------------------------------------------------


def test_split_pattern_breaks_on_sentences_not_only_newlines():
    import re

    text = "First sentence here. Second sentence here! Third one?"
    parts = [p for p in re.split(sp.KOKORO_SPLIT_PATTERN, text) if p.strip()]
    assert len(parts) == 3


def test_long_paragraph_is_bounded():
    text = "word " * 500  # 2500 chars, one paragraph, no sentence punctuation
    bounded = sp.kokoro_split_text(text)
    segments = [s for s in bounded.split("\n") if s]
    assert all(len(s) <= sp.KOKORO_MAX_SEGMENT_CHARS for s in segments)
    assert len(segments) > 1


def test_segmentation_preserves_words_and_order():
    text = (
        "Seat the gasket fully against the flange before torquing. "
        "Tighten the bolts in a star pattern; verify the seal is uniform. "
        "Record the torque value and inspection result before release."
    )
    bounded = sp.kokoro_split_text(text, limit=80)
    assert " ".join(bounded.split()) == " ".join(text.split())


def test_short_text_is_returned_unchanged():
    text = "Short instruction."
    assert sp.kokoro_split_text(text) == text


def test_no_punctuation_paragraph_still_splits_on_whitespace():
    text = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda"
    bounded = sp.kokoro_split_text(text, limit=20)
    segments = [s for s in bounded.split("\n") if s]
    assert all(len(s) <= 20 for s in segments)
    assert " ".join(bounded.split()) == text


def test_invalid_limit_is_rejected():
    with pytest.raises(sp.SpeechError):
        sp.kokoro_split_text("anything", limit=0)


def test_long_token_is_rejected_without_splitting():
    with pytest.raises(sp.SpeechError, match="tts_chunk_too_long"):
        sp.kokoro_split_text("abcdefghijk next", limit=10)
    assert sp.kokoro_split_text("abcdefghij next", limit=10) == "abcdefghij\nnext"


def test_segmentation_is_stable_across_calls():
    text = ("Sentence one is here. Sentence two follows it. "
            "Sentence three closes the paragraph.") * 3
    assert sp.kokoro_split_text(text, limit=60) == sp.kokoro_split_text(text, limit=60)
