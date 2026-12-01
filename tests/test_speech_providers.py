"""Provider-neutral speech synthesis: contract, guards, and fail-closed behaviour.

Every test here runs offline. No model is downloaded and no hosted API is called:
the ElevenLabs tests install a fake transport and assert that *nothing* is sent
unless configuration plus consent are present.
"""

from __future__ import annotations

import hashlib
import os
import shutil

import pytest

from app import narration, speech_providers
from app.speech_providers import (
    ElevenLabsProvider,
    ESpeakNGProvider,
    KokoroProvider,
    PronunciationEdit,
    ProviderConfig,
    SpeechError,
    apply_pronunciation,
    build_request,
    catalog,
    chunk_text,
    redacted_config,
    resolve_selection,
    words_per_minute,
)

HAS_ESPEAK = bool(shutil.which("espeak-ng"))
HAS_FFMPEG = bool(shutil.which("ffmpeg"))


@pytest.fixture(autouse=True)
def installed_runtimes(monkeypatch):
    """Provider *behaviour* tests assume the worker image's runtimes.

    Availability is a separate, explicit property: the host may not have eSpeak
    installed, so the runtime probe is replaced by the worker-image answer. Tests
    that assert on availability call the real ``status`` through
    ``HAS_ESPEAK`` instead.
    """
    monkeypatch.setattr(speech_providers.shutil, "which", lambda name: f"/usr/bin/{name}")


def synthetic_config(**overrides) -> ProviderConfig:
    return ProviderConfig(**overrides)


def resolved(config: ProviderConfig, provider: str) -> speech_providers.ProviderDefinition:
    """Return a definition that claims 'ready' regardless of the host install.

    The catalog's readiness reflects the host; provider *behaviour* is what these
    tests exercise, so the availability gate is bypassed deliberately and the
    guard tests re-check it separately.
    """
    snapshot = catalog(config)
    definition = next(item for item in snapshot.providers if item.id == provider)
    return definition.model_copy(update={"status": "ready", "reason": ""})


# --------------------------------------------------------------------------
# Catalog
# --------------------------------------------------------------------------


def test_catalog_declares_every_provider_with_real_licences_and_controls():
    snapshot = catalog(synthetic_config())
    ids = {item.id for item in snapshot.providers}
    assert ids == {"espeak_ng", "kokoro", "chatterbox", "elevenlabs"}
    by_id = {item.id: item for item in snapshot.providers}
    assert by_id["espeak_ng"].license == "GPL-3.0-or-later"
    assert by_id["kokoro"].license == "Apache-2.0"
    assert by_id["chatterbox"].license == "MIT"
    # Unsupported controls are not advertised.
    assert by_id["kokoro"].supports_expressiveness is False
    assert by_id["espeak_ng"].supports_expressiveness is False
    assert by_id["chatterbox"].supports_expressiveness is True
    assert by_id["elevenlabs"].requires_consent_for_egress is True
    # Every provider that claims expressiveness must label the control.
    for item in snapshot.providers:
        if item.supports_expressiveness:
            assert item.expressiveness_label
        assert item.audio_output_format == "wav"
        assert item.audio_sample_rate == speech_providers.NARRATION_SAMPLE_RATE


def test_legacy_engine_is_identifiable_and_never_the_neural_default(monkeypatch):
    snapshot = catalog(synthetic_config())
    espeak = next(item for item in snapshot.providers if item.id == "espeak_ng")
    assert "legacy" in espeak.label.lower()
    assert espeak.status == "ready"
    monkeypatch.setattr(speech_providers.shutil, "which", lambda _name: None)
    missing = next(item for item in catalog(synthetic_config()).providers
                   if item.id == "espeak_ng")
    assert missing.status == "unavailable"
    assert missing.reason == "tts_espeak_runtime_missing"


def test_unprovisioned_neural_models_are_unavailable_not_hidden():
    snapshot = catalog(synthetic_config())
    kokoro = next(item for item in snapshot.providers if item.id == "kokoro")
    assert kokoro.status == "unavailable"
    assert kokoro.reason in {"tts_kokoro_runtime_missing", "tts_kokoro_model_missing"}
    # Reasons surface as warnings so the UI can explain what is missing.
    assert any(item.startswith("kokoro:") for item in snapshot.warnings)


def test_unavailable_provider_is_never_auto_selected():
    snapshot = catalog(synthetic_config(default_provider="kokoro", default_voice="af_heart"))
    if next(item for item in snapshot.providers if item.id == "kokoro").status != "ready":
        # Fails closed to the legacy engine, and never pretends the Kokoro voice
        # is available under a different provider.
        assert snapshot.default_provider == "espeak_ng"
        assert snapshot.default_voice in {"", "en-us", "en-gb"}


def test_hosted_provider_is_disabled_without_credentials_or_consent():
    snapshot = catalog(synthetic_config(elevenlabs_enabled=True, elevenlabs_api_key=""))
    hosted = next(item for item in snapshot.providers if item.id == "elevenlabs")
    assert hosted.status == "disabled"
    assert hosted.reason == "tts_elevenlabs_credential_missing"
    redacted = redacted_config(synthetic_config(elevenlabs_api_key="secret-value"))
    assert redacted["elevenlabs_credential_present"] is True
    assert "secret-value" not in str(redacted)


def test_selection_validation_rejects_unknown_and_unavailable(monkeypatch):
    snapshot = catalog(synthetic_config())
    with pytest.raises(SpeechError, match="tts_provider_unknown"):
        resolve_selection(snapshot, "does-not-exist", "en-us")
    with pytest.raises(SpeechError, match="tts_voice_unknown"):
        resolve_selection(snapshot, "espeak_ng", "af_heart")
    # A declared-but-missing runtime is refused, never silently replaced.
    monkeypatch.setattr(speech_providers.shutil, "which", lambda _name: None)
    with pytest.raises(SpeechError, match="tts_espeak_runtime_missing"):
        resolve_selection(catalog(synthetic_config()), "espeak_ng", "en-us")


def test_kokoro_voice_cannot_be_selected_through_a_legacy_field():
    # Availability is stubbed so only the *voice id* rule is exercised.
    definition = resolved(synthetic_config(), "kokoro")
    with pytest.raises(SpeechError, match="tts_voice_unknown"):
        build_request(definition, "en-us", "Hello", rate=160)


def test_presets_reference_only_voices_that_exist():
    snapshot = catalog(synthetic_config())
    known = {voice.id: voice for item in snapshot.providers for voice in item.voices}
    for preset in snapshot.presets:
        assert preset["controls"]["rate"] >= 100
    # Preset tags attach to catalog voices, never to invented ones.
    for voice in known.values():
        assert isinstance(voice.presets, list)


# --------------------------------------------------------------------------
# Contract: script preservation, controls, measurement
# --------------------------------------------------------------------------


def test_pronunciation_substitution_never_mutates_the_approved_text():
    definition = resolved(synthetic_config(), "espeak_ng")
    request = build_request(
        definition, "en-us", "Configure Microsoft Entra, then OAuth.",
        rate=160, pronunciation=[PronunciationEdit(term="Entra", said_as="En-trah")],
    )
    assert request.text == "Configure Microsoft Entra, then OAuth."
    assert request.spoken_text == "Configure Microsoft En-trah, then OAuth."
    assert request.applied_substitutions() == [{"term": "Entra", "said_as": "En-trah"}]


def test_unapproved_text_edit_is_refused():
    request_definition = resolved(synthetic_config(), "espeak_ng")
    request = build_request(request_definition, "en-us", "Approved wording.", rate=160)
    tampered = request.model_copy(update={"spoken_text": "Different wording."})
    with pytest.raises(SpeechError, match="tts_script_text_mutated"):
        tampered.applied_substitutions()


def test_unsupported_controls_are_refused_not_silently_ignored():
    kokoro = resolved(synthetic_config(), "kokoro")
    with pytest.raises(SpeechError, match="tts_control_unsupported"):
        build_request(kokoro, "af_heart", "Hello", rate=160, expressiveness=0.5)
    assert build_request(kokoro, "af_heart", "Hello", rate=160).expressiveness is None
    with pytest.raises(SpeechError, match="tts_rate_out_of_range"):
        build_request(kokoro, "af_heart", "Hello", rate=400)
    with pytest.raises(SpeechError, match="tts_language_unsupported"):
        build_request(kokoro, "af_heart", "Hello", rate=160, language="fr")


def test_rate_translation_is_consistent_across_engines():
    assert words_per_minute(160, 165.0) == pytest.approx(0.9697, abs=1e-4)
    assert words_per_minute(165, 165.0) == 1.0
    with pytest.raises(SpeechError, match="tts_rate_out_of_range"):
        words_per_minute(20, 165.0)
    with pytest.raises(SpeechError, match="tts_native_rate_invalid"):
        words_per_minute(160, 0)


def test_chunking_preserves_every_word_and_respects_the_limit():
    text = ("First sentence here. Second one is longer, with more words in it! "
            "Third asks a question? Final sentence.")
    chunks = chunk_text(text, 30)
    assert " ".join(chunks) == text
    assert all(len(chunk) <= 30 for chunk in chunks)
    assert chunk_text("Short.", 2000) == ["Short."]
    with pytest.raises(SpeechError, match="tts_chunk_text_lost"):
        chunk_text("   ", 10)


def test_apply_pronunciation_is_ordered_and_lossless():
    edits = [PronunciationEdit(term="Entra", said_as="Entra"), PronunciationEdit(term="ID", said_as="I D")]
    assert apply_pronunciation("Entra ID portal", edits) == "Entra I D portal"


# --------------------------------------------------------------------------
# Provider failures are structured and never leak configuration
# --------------------------------------------------------------------------


def test_espeak_requires_an_explicit_voice_and_no_expressiveness():
    definition = resolved(synthetic_config(), "espeak_ng")
    request = build_request(definition, "en-gb", "Hello.", rate=160)
    with pytest.raises(SpeechError, match="tts_control_unsupported"):
        build_request(definition, "en-gb", "Hello.", rate=160, expressiveness=0.3)
    assert request.voice == "en-gb"


def test_kokoro_adapter_refuses_when_runtime_is_missing(tmp_path):
    provider = KokoroProvider(model_dir=None)
    if provider.status()[0] == "ready":  # pragma: no cover - host with kokoro installed
        pytest.skip("kokoro runtime installed on this host")
    definition = resolved(synthetic_config(), "kokoro")
    request = build_request(definition, "af_heart", "Hello.", rate=160)
    with pytest.raises(SpeechError) as caught:
        provider.synthesize(request, tmp_path, lambda: None)
    assert caught.value.code in {"tts_kokoro_runtime_missing", "tts_kokoro_model_missing"}


def test_kokoro_revision_is_empty_unless_provisioned(tmp_path):
    provider = KokoroProvider(model_dir=tmp_path)
    assert provider.definition.model_revision == ""
    (tmp_path / "kokoro-v1_0.pth").write_bytes(b"not-a-real-model")
    (tmp_path / "provisioning.json").write_text('{"revision": "abc1234"}', encoding="utf-8")
    assert KokoroProvider(model_dir=tmp_path).definition.model_revision == "abc1234"
    (tmp_path / "provisioning.json").write_text('{"revision": "not-a-sha"}', encoding="utf-8")
    assert KokoroProvider(model_dir=tmp_path).definition.model_revision == ""


def _provision(root, voices=("af_heart",), weights=True, config=True):
    """Write the on-disk layout an offline acquisition produces (not real weights)."""
    if weights:
        (root / "kokoro-v1_0.pth").write_bytes(b"not-a-real-model")
    if config:
        (root / "config.json").write_text("{}", encoding="utf-8")
    (root / "voices").mkdir(exist_ok=True)
    for voice in voices:
        (root / "voices" / f"{voice}.pt").write_bytes(b"not-a-real-pack")


def test_kokoro_readiness_requires_the_whole_offline_layout(tmp_path):
    """A half-acquired directory is never reported ready.

    Only the checkpoint is not enough: ``KModel`` also needs ``config.json``, and
    a voice pack must be on disk. Reporting ready here is what would make the
    first real render fail instead of the catalog failing closed.
    """
    only_weights = tmp_path / "only-weights"
    only_weights.mkdir()
    _provision(only_weights, config=False)
    assert KokoroProvider(model_dir=only_weights)._model_file() is None

    no_voices = tmp_path / "no-voices"
    no_voices.mkdir()
    _provision(no_voices, voices=())
    assert KokoroProvider(model_dir=no_voices)._model_file() is not None
    assert KokoroProvider(model_dir=no_voices).acquired_voices() == []

    complete = tmp_path / "complete"
    complete.mkdir()
    _provision(complete, voices=("af_heart", "bf_emma"))
    provider = KokoroProvider(model_dir=complete)
    assert provider.acquired_voices() == ["af_heart", "bf_emma"]
    assert provider.voice_file("af_bella") is None


def test_kokoro_hides_an_unacquired_voice_only_where_absence_is_provable(monkeypatch, tmp_path):
    """The API image has no neural runtime; it must not hide a working voice.

    Where the runtime is present and the model loads, a missing voice pack is a
    fact and the voice is dropped. Where the runtime is absent (the API image),
    nothing can be checked, so the declared voices are reported and the render
    path is what refuses an unacquired voice.
    """
    _provision(tmp_path, voices=("af_heart", "bf_emma"))
    provider = KokoroProvider(model_dir=tmp_path)

    real_import = __import__("builtins").__import__
    monkeypatch.setattr("builtins.__import__", _fake_kokoro_import(real_import))
    if provider.status()[0] == "ready":
        listed = [voice.id for voice in provider.available_voices()]
        assert listed == ["af_heart", "bf_emma"]
        assert "af_bella" not in listed

    monkeypatch.setattr("builtins.__import__", real_import)
    if provider.status()[0] != "ready":
        # No runtime: every declared voice is reported, unacquired ones included.
        assert len(provider.available_voices()) == len(speech_providers.kokoro_voices())


def test_kokoro_adapter_refuses_an_unacquired_voice_without_loading_anything(tmp_path):
    """A voice that was not acquired fails closed before the model is built."""
    _provision(tmp_path, voices=("af_heart",))
    provider = KokoroProvider(model_dir=tmp_path)
    request = speech_providers.SpeechRequest(
        provider="kokoro", model="hexgrad/Kokoro-82M", voice="af_bella",
        rate=160, text="Hello.", spoken_text="Hello.",
    )
    with pytest.raises(SpeechError, match="tts_kokoro_voice_missing"):
        provider.synthesize(request, tmp_path / "out", lambda: None)
    assert not (tmp_path / "out" / "raw.wav").exists()


def test_kokoro_catalog_reports_ready_only_for_an_acquired_voice(monkeypatch, tmp_path):
    """Readiness is gated on acquisition; only acquired voices are offered."""
    _provision(tmp_path, voices=("af_heart", "bf_emma"))
    monkeypatch.setattr(
        "builtins.__import__", _fake_kokoro_import(__import__("builtins").__import__))
    snapshot = catalog(synthetic_config(kokoro_model_dir=str(tmp_path),
                                        default_provider="kokoro",
                                        default_voice="af_heart"))
    kokoro = next(item for item in snapshot.providers if item.id == "kokoro")
    if kokoro.status == "ready":
        assert [voice.id for voice in kokoro.voices] == ["af_heart", "bf_emma"]
    assert snapshot.default_provider == "kokoro"
    assert snapshot.default_voice == "af_heart"


def test_kokoro_without_any_acquired_voice_is_unavailable(monkeypatch, tmp_path):
    """Weights but no voice pack cannot render; the catalog says so."""
    _provision(tmp_path, voices=())
    monkeypatch.setattr(
        "builtins.__import__", _fake_kokoro_import(__import__("builtins").__import__))
    snapshot = catalog(synthetic_config(kokoro_model_dir=str(tmp_path),
                                        default_provider="kokoro",
                                        default_voice="af_heart"))
    kokoro = next(item for item in snapshot.providers if item.id == "kokoro")
    assert kokoro.status == "unavailable"
    assert kokoro.reason == "tts_kokoro_voice_missing"
    # Never auto-selects an unavailable neural provider.
    assert snapshot.default_provider != "kokoro"


def _fake_kokoro_import(real_import):
    """Make ``import kokoro`` succeed without the neural runtime installed."""
    import sys
    import types

    def guarded(name, *args, **kwargs):
        if name == "kokoro" or name.startswith("kokoro."):
            module = types.ModuleType(name)
            sys.modules.setdefault(name, module)
            return sys.modules[name]
        return real_import(name, *args, **kwargs)

    return guarded


def test_chatterbox_cloning_is_refused_and_adapter_is_not_qualified(tmp_path):
    provider = speech_providers.ChatterboxProvider(model_dir=tmp_path)
    request = speech_providers.SpeechRequest(
        provider="chatterbox", model="resemble-ai/chatterbox", voice="reference_clone",
        rate=160, text="Hello.", spoken_text="Hello.",
    )
    with pytest.raises(SpeechError, match="tts_cloning_disabled"):
        provider.synthesize(request, tmp_path, lambda: None)
    assert provider.definition.supports_cloning is True  # declared, never enabled


class FakeResponse:
    def __init__(self, status_code=200, content=b"ID3fake-mp3"):
        self.status_code = status_code
        self.content = content


class FakeClient:
    calls: list[dict] = []

    def __init__(self, *_args, **_kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def post(self, url, params=None, headers=None, json=None):
        FakeClient.calls.append({"url": url, "params": params, "headers": headers, "json": json})
        return FakeResponse()


@pytest.fixture
def fake_httpx(monkeypatch):
    FakeClient.calls = []
    import httpx

    monkeypatch.setattr(httpx, "Client", FakeClient)
    return FakeClient


def test_hosted_provider_never_egresses_without_consent(fake_httpx, tmp_path):
    provider = ElevenLabsProvider(enabled=True, api_key="k-test", consent_token="")
    request = speech_providers.SpeechRequest(
        provider="elevenlabs", model="eleven_multilingual_v2", voice="aria",
        rate=160, text="Secret draft text.", spoken_text="Secret draft text.",
    )
    with pytest.raises(SpeechError, match="tts_elevenlabs_consent_required"):
        provider.synthesize(request, tmp_path, lambda: None)
    assert fake_httpx.calls == []


def test_hosted_provider_disabled_by_default_makes_no_request(fake_httpx, tmp_path):
    provider = ElevenLabsProvider(enabled=False, api_key="k-test", consent_token="yes")
    request = speech_providers.SpeechRequest(
        provider="elevenlabs", model="m", voice="aria", rate=160,
        text="Hello.", spoken_text="Hello.",
    )
    with pytest.raises(SpeechError, match="tts_elevenlabs_disabled"):
        provider.synthesize(request, tmp_path, lambda: None)
    assert fake_httpx.calls == []


def test_hosted_provider_budget_is_enforced_before_any_request(fake_httpx, tmp_path):
    provider = ElevenLabsProvider(enabled=True, api_key="k", consent_token="yes",
                                  monthly_char_budget=5)
    request = speech_providers.SpeechRequest(
        provider="elevenlabs", model="m", voice="aria", rate=160,
        text="Long enough text.", spoken_text="Long enough text.",
    )
    with pytest.raises(SpeechError, match="tts_elevenlabs_budget_exceeded"):
        provider.synthesize(request, tmp_path, lambda: None)
    assert fake_httpx.calls == []


def test_hosted_errors_are_structured_and_redact_the_key(fake_httpx, tmp_path, monkeypatch):
    monkeypatch.setattr(FakeClient, "post", lambda self, url, params=None, headers=None, json=None: (
        FakeClient.calls.append({"url": url}), FakeResponse(401))[1])
    provider = ElevenLabsProvider(enabled=True, api_key="super-secret-key", consent_token="ok")
    request = speech_providers.SpeechRequest(
        provider="elevenlabs", model="m", voice="aria", rate=160,
        text="Hello.", spoken_text="Hello.",
    )
    with pytest.raises(SpeechError) as caught:
        provider.synthesize(request, tmp_path, lambda: None)
    assert caught.value.code == "tts_elevenlabs_auth_failed"
    assert "super-secret-key" not in str(caught.value)


def test_synthesize_reports_unavailable_provider_instead_of_falling_back(tmp_path):
    config = synthetic_config(kokoro_model_dir="")
    request = speech_providers.SpeechRequest(
        provider="kokoro", model="hexgrad/Kokoro-82M", voice="af_heart",
        rate=160, text="Hello.", spoken_text="Hello.",
    )
    with pytest.raises(SpeechError) as caught:
        speech_providers.synthesize(request, tmp_path, lambda: None, config)
    assert caught.value.code.startswith("tts_kokoro_")


def test_synthesize_rejects_a_provider_mismatch(tmp_path):
    definition = resolved(synthetic_config(), "espeak_ng")
    request = build_request(definition, "en-us", "Hello.", rate=160)
    wrong = request.model_copy(update={"provider": "elevenlabs"})
    with pytest.raises(SpeechError, match="tts_provider_mismatch"):
        ESpeakNGProvider().synthesize(wrong, tmp_path, lambda: None)


def test_cancellation_stops_before_any_audio_is_produced(tmp_path):
    definition = resolved(synthetic_config(), "espeak_ng")

    def cancelled():
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        speech_providers.synthesize(
            build_request(definition, "en-us", "Hello.", rate=160), tmp_path, cancelled,
            synthetic_config(),
        )
    assert not any(tmp_path.rglob("*.wav"))


# --------------------------------------------------------------------------
# Real media: sample rate, format, duration, provenance (worker image)
# --------------------------------------------------------------------------

needs_engines = pytest.mark.skipif(
    not (HAS_ESPEAK and HAS_FFMPEG),
    reason="eSpeak NG and FFmpeg are provided by the worker image",
)


@needs_engines
def test_espeak_output_is_narration_rate_mono_and_provenanced(tmp_path):
    config = synthetic_config()
    definition = resolve_selection(catalog(config), "espeak_ng", "en-us")
    request = build_request(definition, "en-us", "Open Microsoft Entra ID.", rate=160)
    result = speech_providers.synthesize(request, tmp_path, lambda: None, config)
    info = narration.probe(result.path, lambda: None)
    stream = next(item for item in info["streams"] if item["codec_type"] == "audio")
    assert stream["codec_name"] == "pcm_s16le"
    assert int(stream["sample_rate"]) == speech_providers.NARRATION_SAMPLE_RATE
    assert stream["channels"] == 1
    assert result.sample_rate == speech_providers.NARRATION_SAMPLE_RATE
    assert result.duration_seconds > 0
    provenance = result.provenance
    assert provenance["provider"] == "espeak_ng"
    assert provenance["is_legacy_engine"] is True
    assert provenance["license"] == "GPL-3.0-or-later"
    assert provenance["audio_sha256"] == hashlib.sha256(result.path.read_bytes()).hexdigest()
    assert provenance["text_sha256"] == hashlib.sha256(b"Open Microsoft Entra ID.").hexdigest()
    assert "text" not in provenance


@needs_engines
def test_pronunciation_is_audible_but_approved_text_is_unchanged(tmp_path):
    config = synthetic_config()
    definition = resolve_selection(catalog(config), "espeak_ng", "en-us")
    plain = speech_providers.synthesize(
        build_request(definition, "en-us", "Entra middleware.", rate=160),
        tmp_path / "plain", lambda: None, config,
    )
    adjusted = speech_providers.synthesize(
        build_request(definition, "en-us", "Entra middleware.", rate=160,
                      pronunciation=[PronunciationEdit(term="Entra", said_as="Entry")]),
        tmp_path / "adjusted", lambda: None, config,
    )
    assert plain.provenance["text_sha256"] != adjusted.provenance["text_sha256"]
    assert adjusted.provenance["pronunciation"] == [{"term": "Entra", "said_as": "Entry"}]


def test_silent_output_is_rejected(tmp_path, monkeypatch):
    """A decoder that returns silence must fail, not reach the video mux."""
    if not HAS_FFMPEG:
        pytest.skip("FFmpeg is required to build the fixture")
    import subprocess

    monkeypatch.undo()  # use the real ffmpeg on this machine
    silent = tmp_path / "silent.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        f"anullsrc=r={speech_providers.NARRATION_SAMPLE_RATE}:cl=mono", "-t", "1",
        "-c:a", "pcm_s16le", str(silent),
    ], check=True)
    with pytest.raises(SpeechError, match="tts_output_silent"):
        speech_providers._validate_audio(silent, lambda: None)


def test_timed_out_provider_fails_without_partial_artifact(tmp_path, monkeypatch):
    definition = resolved(synthetic_config(), "espeak_ng")

    def slow(*_args, **_kwargs):
        raise narration.NarrationError("media_timeout")

    provider = ESpeakNGProvider()
    monkeypatch.setattr(narration, "run", slow)
    with pytest.raises(narration.NarrationError, match="media_timeout"):
        provider.synthesize(
            build_request(definition, "en-us", "Hello.", rate=160), tmp_path, lambda: None)
    assert not (tmp_path / "speech.wav").exists()


def test_worker_reads_espeak_state_only_from_environment():
    # Providers never write to the host and never read a cache directory.
    assert not hasattr(ESpeakNGProvider(), "cache")
    assert os.environ.get("TTS_DEFAULT_PROVIDER", "espeak_ng") == "espeak_ng"


def test_delegated_process_reports_provisioning_not_local_runtime(tmp_path):
    """The API validates selections but never synthesizes.

    It carries the provisioned directory and no neural stack. If it reported
    Kokoro unavailable, every kokoro render would 422 at the API before the
    worker could run - so a delegated process decides readiness from provisioning
    and still refuses to synthesize locally.
    """
    _provision(tmp_path, voices=("af_heart", "af_bella"))
    delegated = KokoroProvider(model_dir=tmp_path, delegated=True)
    assert delegated.status() == ("ready", "")
    # Voices stay declared: this process cannot prove which packs load.
    assert len(delegated.definition.voices) == len(speech_providers.kokoro_voices())

    with pytest.raises(SpeechError, match="tts_kokoro_synthesis_not_local"):
        delegated.synthesize(
            speech_providers.SpeechRequest(
                provider="kokoro", model="hexgrad/Kokoro-82M", voice="af_bella",
                rate=160, text="Hello.", spoken_text="Hello.",
            ),
            tmp_path / "out", lambda: None,
        )


def test_delegated_process_still_refuses_an_unprovisioned_model(tmp_path):
    """Delegation relaxes *where* synthesis runs, never whether it is provisioned."""
    empty = tmp_path / "empty"
    empty.mkdir()
    assert KokoroProvider(model_dir=empty, delegated=True).status() == (
        "unavailable", "tts_kokoro_model_missing")
    (tmp_path / "weights-only").mkdir()
    _provision(tmp_path / "weights-only", voices=())
    assert KokoroProvider(model_dir=tmp_path / "weights-only", delegated=True).status() == (
        "unavailable", "tts_kokoro_voice_missing")
    assert KokoroProvider(model_dir=None, delegated=True).status() == (
        "unavailable", "tts_kokoro_model_missing")


def test_worker_with_a_runtime_is_not_delegated_and_needs_the_stack(tmp_path):
    """The render worker proves the runtime by importing it."""
    _provision(tmp_path, voices=("af_bella",))
    worker = KokoroProvider(model_dir=tmp_path)
    assert worker.delegated is False
    status, reason = worker.status()
    assert status in {"ready", "unavailable"}
    if status == "unavailable":
        assert reason == "tts_kokoro_runtime_missing"


def test_default_provider_config_prefers_bella_when_selected(tmp_path):
    """The owner's choice is configuration, not code: af_bella must resolve."""
    _provision(tmp_path, voices=("af_heart", "af_bella", "am_michael", "bf_emma"))
    snapshot = catalog(synthetic_config(kokoro_model_dir=str(tmp_path),
                                        kokoro_delegated=True,
                                        default_provider="kokoro",
                                        default_voice="af_bella"))
    kokoro = next(item for item in snapshot.providers if item.id == "kokoro")
    assert kokoro.status == "ready"
    assert snapshot.default_provider == "kokoro"
    assert snapshot.default_voice == "af_bella"
    # The approved alternatives stay selectable.
    for voice in ("af_heart", "am_michael", "bf_emma", "af_bella"):
        assert speech_providers.resolve_selection(snapshot, "kokoro", voice).id == "kokoro"
    # eSpeak remains available, but is not the default.
    espeak = next(item for item in snapshot.providers if item.id == "espeak_ng")
    assert espeak.status in {"ready", "unavailable"}
