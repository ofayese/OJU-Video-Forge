"""Deterministic tests for provider-agnostic inference routing (Ollama + llama.cpp).

These tests exercise provider selection, constructor wiring, request serialization and
provenance without any network, database or Redis access.
"""

from __future__ import annotations

import pytest

from app import adapters
from app.agents import AgentUnavailableError
from app.config import Settings
from app.inference_coordination import InferenceCoordinationError
from app.inference_providers import GenerationOptions, InferenceProvider
from app.inference_providers.llama_cpp_adapter import LlamaCppAdapter

GGUF_SHA256 = "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"
GGUF_NAME = "qwen2.5-7b-instruct-q4_k_m.gguf"


# --------------------------------------------------------------------------- helpers
def settings_for(**overrides) -> Settings:
    """Settings with a valid Ollama vision + training-text role and llama.cpp ready."""
    base = {
        "app_env": "test",
        "agents_enabled": True,
        "agent_provider": "ollama",
        "agent_url": "http://ollama:11434",
        "agent_model": "qwen3-vl:4b",
        "agent_model_digest": "a" * 64,
        "training_text_provider": "ollama",
        "training_text_url": "http://ollama:11434",
        "training_text_model": "writer:1",
        "training_text_model_digest": "b" * 64,
        "llama_cpp_enabled": True,
        "llama_cpp_url": "http://llama-cpp:8080",
        "llama_cpp_model": GGUF_NAME,
        "llama_cpp_model_digest": GGUF_SHA256,
    }
    base.update(overrides)
    return Settings(**base)


def llama_selected(**overrides) -> Settings:
    """Ollama vision plus an explicitly selected, enabled llama.cpp training text role."""
    return settings_for(training_text_provider="llama_cpp", **overrides)


def patch_settings(monkeypatch, settings: Settings) -> None:
    """Replace adapters.get_settings with a zero-argument callable returning `settings`."""
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)


class RecordingClient:
    """Minimal httpx.Client stand-in that records the request it is given."""

    def __init__(self, response_json=None, status_code=200):
        self.requests: list[dict] = []
        self._response_json = response_json or {}
        self._status_code = status_code

    def post(self, path, json=None, raise_for_status=True, timeout=None):
        self.requests.append({"path": path, "json": json})
        return RecordingResponse(self._response_json, self._status_code)


class RecordingResponse:
    def __init__(self, payload, status_code):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


# --------------------------------------------------------------- config dataclass
def test_llama_cpp_config_validates_model_identity_and_digest():
    config = adapters.LlamaCppConfig(
        url="http://llama-cpp:8080",
        model=GGUF_NAME,
        model_digest=GGUF_SHA256,
        stage_timeout_seconds=60,
        generation_timeout_seconds=300,
    )
    assert config.complete
    config.validate()

    # A model name is not an artifact digest.
    bad = adapters.LlamaCppConfig(
        url="http://llama-cpp:8080",
        model=GGUF_NAME,
        model_digest=GGUF_NAME,
        stage_timeout_seconds=60,
        generation_timeout_seconds=300,
    )
    assert not bad.complete
    with pytest.raises(AgentUnavailableError, match="llama_cpp_configuration_invalid"):
        bad.validate()


def test_llama_cpp_config_rejects_public_endpoint():
    config = adapters.LlamaCppConfig(
        url="https://example.com:8080",
        model=GGUF_NAME,
        model_digest=GGUF_SHA256,
        stage_timeout_seconds=60,
        generation_timeout_seconds=300,
    )
    with pytest.raises(AgentUnavailableError, match="llama_cpp_endpoint_not_canonical"):
        config.validate()


def test_llama_cpp_config_rejects_ollama_endpoint():
    # llama.cpp must never be pointed at the Ollama service by accident.
    config = adapters.LlamaCppConfig(
        url="http://ollama:11434",
        model=GGUF_NAME,
        model_digest=GGUF_SHA256,
        stage_timeout_seconds=60,
        generation_timeout_seconds=300,
    )
    with pytest.raises(AgentUnavailableError, match="llama_cpp_endpoint_not_canonical"):
        config.validate()


def test_llama_cpp_role_config_reads_settings(monkeypatch):
    patch_settings(monkeypatch, llama_selected())
    config = adapters.llama_cpp_role_config()
    assert config.role == "training_text"
    assert config.provider == "llama_cpp"
    assert config.url == "http://llama-cpp:8080"
    assert config.model_digest == GGUF_SHA256


def test_llama_cpp_config_requires_explicit_enablement():
    config = adapters.LlamaCppConfig(
        url="http://llama-cpp:8080",
        model=GGUF_NAME,
        model_digest=GGUF_SHA256,
        stage_timeout_seconds=60,
        generation_timeout_seconds=300,
    )
    with pytest.raises(AgentUnavailableError, match="llama_cpp_provider_disabled"):
        config.validate(enabled=False)


# --------------------------------------------------------------- adapter factory
def test_get_llama_cpp_adapter_uses_real_constructor_signature(monkeypatch):
    patch_settings(monkeypatch, llama_selected())
    adapter = adapters.get_llama_cpp_adapter()
    assert isinstance(adapter, LlamaCppAdapter)
    # Mirrors LlamaCppAdapter.__init__(url, model, digest) - three positional args.
    assert adapter.url == "http://llama-cpp:8080"
    assert adapter.model == GGUF_NAME
    assert adapter.digest == GGUF_SHA256


def test_get_llama_cpp_adapter_fails_closed_when_disabled(monkeypatch):
    patch_settings(monkeypatch, llama_selected(llama_cpp_enabled=False))
    with pytest.raises(AgentUnavailableError, match="llama_cpp_provider_unconfigured"):
        adapters.get_llama_cpp_adapter()


# ------------------------------------------------------------------- routing
def test_training_text_routes_to_llama_cpp_when_selected_and_enabled(monkeypatch):
    patch_settings(monkeypatch, llama_selected())
    adapter = adapters.get_training_text_adapter()
    assert isinstance(adapter, LlamaCppAdapter)


def test_training_text_keeps_ollama_default(monkeypatch):
    patch_settings(monkeypatch, settings_for())
    adapter = adapters.get_training_text_adapter()
    assert isinstance(adapter, adapters.TrainingTextAdapter)
    assert not isinstance(adapter, LlamaCppAdapter)


def test_declaring_llama_cpp_provider_without_enablement_fails_closed(monkeypatch):
    # Explicitly selected but LLAMA_CPP_ENABLED is false: never silently becomes Ollama.
    patch_settings(monkeypatch, llama_selected(llama_cpp_enabled=False))
    with pytest.raises(AgentUnavailableError, match="llama_cpp_provider_disabled"):
        adapters.get_training_text_adapter()


def test_enabling_llama_cpp_does_not_switch_provider_by_itself(monkeypatch):
    # The compose overlay sets LLAMA_CPP_ENABLED; that alone must not change routing.
    patch_settings(monkeypatch, settings_for())
    adapter = adapters.get_training_text_adapter()
    assert isinstance(adapter, adapters.TrainingTextAdapter)


def test_training_text_selected_llama_cpp_never_falls_back_to_ollama(monkeypatch):
    # llama.cpp selected and enabled but its model identity is incomplete.
    patch_settings(monkeypatch, llama_selected(llama_cpp_model_digest=""))
    with pytest.raises(AgentUnavailableError, match="llama_cpp_configuration_invalid"):
        adapters.get_training_text_adapter()


def test_training_text_rejects_non_canonical_llama_cpp_endpoint(monkeypatch):
    patch_settings(
        monkeypatch, llama_selected(llama_cpp_url="http://localhost:8080")
    )
    with pytest.raises(AgentUnavailableError, match="llama_cpp_endpoint_not_canonical"):
        adapters.get_training_text_adapter()


def test_vision_role_stays_on_ollama_when_training_text_uses_llama_cpp(monkeypatch):
    patch_settings(monkeypatch, llama_selected())
    vision = adapters.get_vision_adapter()
    assert isinstance(vision, adapters.VisionInferenceAdapter)
    assert not isinstance(vision, LlamaCppAdapter)
    assert vision.endpoint == "http://ollama:11434"
    assert vision.model == "qwen3-vl:4b"

    text = adapters.get_training_text_adapter()
    assert isinstance(text, LlamaCppAdapter)


# ------------------------------------------------------------------- status
def test_training_text_status_reports_llama_cpp_provider(monkeypatch):
    patch_settings(monkeypatch, llama_selected())
    status = adapters.training_text_status()
    assert status["role"] == "training_text"
    assert status["status"] == "configured"
    assert status["provider"]["provider"] == "llama_cpp"
    assert status["provider"]["model_digest"] == GGUF_SHA256
    assert status["runtime_validated"] is False


def test_training_text_status_disabled_when_llama_cpp_not_enabled(monkeypatch):
    patch_settings(monkeypatch, llama_selected(llama_cpp_enabled=False))
    status = adapters.training_text_status()
    assert status["status"] == "disabled"
    assert status["reason"] == "llama_cpp_provider_disabled"


def test_training_text_status_unconfigured_without_digest(monkeypatch):
    patch_settings(monkeypatch, llama_selected(llama_cpp_model_digest=""))
    status = adapters.training_text_status()
    assert status["status"] == "unconfigured"
    assert status["reason"] == "llama_cpp_unconfigured"


# ------------------------------------------------------- serialization + provenance
def test_llama_cpp_generate_serializes_openai_chat_payload(monkeypatch):
    adapter = LlamaCppAdapter("http://llama-cpp:8080", GGUF_NAME, GGUF_SHA256)
    client = RecordingClient(
        {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
    )
    monkeypatch.setattr(adapter, "_client", client)

    result = adapter.generate(
        [{"role": "user", "content": "hello"}],
        GenerationOptions(stop_sequences=["\n\n"]),
    )

    assert client.requests[0]["path"] == "http://llama-cpp:8080/v1/chat/completions"
    payload = client.requests[0]["json"]
    assert payload["model"] == GGUF_NAME
    assert payload["stream"] is False
    assert payload["stop"] == ["\n\n"]
    assert payload["messages"] == [{"role": "user", "content": "hello"}]
    assert result["content"] == "ok"


def test_llama_cpp_structured_generation_parses_json(monkeypatch):
    adapter = LlamaCppAdapter("http://llama-cpp:8080", GGUF_NAME, GGUF_SHA256)
    client = RecordingClient(
        {"choices": [{"message": {"content": '{"a": 1}'}, "finish_reason": "stop"}]}
    )
    monkeypatch.setattr(adapter, "_client", client)
    assert adapter.generate_structured([], {"type": "object"}) == {"a": 1}


def test_llama_cpp_provenance_is_full_sha256_not_endpoint_hash():
    adapter = LlamaCppAdapter("http://llama-cpp:8080", GGUF_NAME, GGUF_SHA256)
    provenance = adapter.provenance()
    assert provenance["provider"] == "llama_cpp"
    assert provenance["model"] == GGUF_NAME
    assert provenance["model_digest"] == GGUF_SHA256
    assert len(provenance["model_digest"]) == 64
    # Endpoint identity is separate and must not stand in for the artifact digest.
    assert provenance["endpoint_sha256"] != provenance["model_digest"]
    assert len(provenance["endpoint_sha256"]) == 64


def test_llama_cpp_training_generation_requires_active_inference_lease():
    # The adapter is a transport; it refuses to touch the network without the
    # caller's coordination boundary (same rule as the shared Ollama transport).
    adapter = LlamaCppAdapter("http://llama-cpp:8080", GGUF_NAME, GGUF_SHA256)
    with pytest.raises(
        InferenceCoordinationError, match="inference_coordination_required"
    ):
        adapter.generate_training(
            {"frames": [], "approved_steps": [], "duration_ms": 0,
             "request": {}},
            lambda: None,
        )


def test_provider_contract_satisfied_by_llama_cpp_adapter():
    assert issubclass(LlamaCppAdapter, InferenceProvider)
    assert not LlamaCppAdapter.__abstractmethods__


def test_ollama_training_adapter_keeps_its_own_transport_contract():
    # TrainingTextAdapter intentionally extends the shared Ollama transport rather
    # than InferenceProvider; routing must not have changed that.
    from app.agents import LocalOllamaAdapter

    assert issubclass(adapters.TrainingTextAdapter, LocalOllamaAdapter)
    assert not issubclass(adapters.TrainingTextAdapter, LlamaCppAdapter)
